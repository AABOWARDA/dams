"""
رصد التغيرات على أنهار إثيوبيا — مسح دوري على Google Earth Engine.

ما يفعله كل تشغيل:
  1) مياه جديدة: قناع مياه من Sentinel-1 (VV) في آخر `recent_days` يوماً، مقارنةً بنفس الفترة
     من العام السابق + JRC Global Surface Water، داخل نطاق حول شبكة الأنهار (HydroSHEDS).
     يُشترط ظهور المياه في المسارين الصاعد والهابط حين يتوفران (لاستبعاد ظل الرادار في الخوانق).
  2) نشاط إنشائي: تربة مكشوفة جديدة من Sentinel-2 (BSI/NDVI) قرب الأنهار ومناطق السدود المخططة.
  3) عرض النهر: نسبة المياه عند نقاط مراقبة محددة مقارنةً بنفس الفترة من العام السابق.
ثم يدمج النتائج مع السجل (history.json) لحساب الاستمرارية، ويحدد درجة التنبيه، ويكتب alerts.json،
ويرسل رسالة تيليجرام عند كل إنذار جديد أو تصعيد.

التشغيل:
  python monitor/detect.py                 # مسح كامل
  python monitor/detect.py --date 2026-12-13
  python monitor/detect.py --selftest      # اختبار منطق التنبيه بدون Earth Engine

متغيرات البيئة: EE_PROJECT، و(للتشغيل الآلي) EE_SERVICE_ACCOUNT و EE_KEY_JSON،
واختيارياً TELEGRAM_TOKEN و TELEGRAM_CHAT_ID.
"""
import argparse
import datetime as dt
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "monitor", "config.json"), encoding="utf-8"))
DATA = os.path.join(ROOT, "data")
LEVEL_RANK = {"watch": 0, "warning": 1, "alarm": 2}
TYPE_AR = {"new_water": "مياه جديدة", "construction": "نشاط إنشائي",
           "width_drop": "انخفاض عرض النهر", "known_growth": "تغير في خزان معروف"}


# ---------------------------------------------------------------- Earth Engine
def ee_init():
    import ee
    project = os.environ.get("EE_PROJECT")
    sa, key = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON")
    if sa and key:
        ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=project)
    else:
        ee.Initialize(project=project)
    return ee


def safe(ee, col, bands):
    """Append one fully-masked image so reductions of an empty collection still have bands."""
    blank = ee.Image.constant([0] * len(bands)).rename(bands).updateMask(0)
    return col.merge(ee.ImageCollection([blank]))


def s1_water(ee, geom, start, end):
    """Returns (water_mask, pass_count) for a window; water must hold in both orbit directions when both exist."""
    th, minp, frac = CFG["s1_water_db"], CFG["s1_min_passes"], CFG["s1_min_fraction"]
    col = (ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(geom).filterDate(start, end)
           .filter(ee.Filter.eq("instrumentMode", "IW"))
           .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV")).select("VV"))

    def wet(img):
        return img.updateMask(img.gt(-30)).lt(th).rename("w")

    def stats(direction):
        c = col.filter(ee.Filter.eq("orbitProperties_pass", direction)).map(wet)
        c = safe(ee, c, ["w"])
        return c.mean().unmask(0), c.count().unmask(0)

    fa, na = stats("ASCENDING")
    fd, nd = stats("DESCENDING")
    both = na.gte(2).And(nd.gte(2))
    w_both = fa.gte(frac).And(fd.gte(frac))
    w_single = fa.max(fd).gte(0.75).And(na.add(nd).gte(minp))
    water = w_single.where(both, w_both).focal_mode(1)
    return water.rename("water"), na.add(nd).rename("n")


def s1_any(ee, geom, start, end):
    """Lenient water frequency for the reference window (anything wet ≥ ref_water_fraction)."""
    col = (ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(geom).filterDate(start, end)
           .filter(ee.Filter.eq("instrumentMode", "IW"))
           .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV")).select("VV")
           .map(lambda i: i.updateMask(i.gt(-30)).lt(CFG["s1_water_db"]).rename("w")))
    return safe(ee, col, ["w"]).mean().unmask(0).gte(CFG["ref_water_fraction"])


def s2_bsi(ee, geom, start, end):
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    col = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(geom).filterDate(start, end)
           .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 60))
           .linkCollection(cs, ["cs"])
           .map(lambda i: i.updateMask(i.select("cs").gte(0.6)).select(["B2", "B4", "B8", "B11"])))
    m = safe(ee, col, ["B2", "B4", "B8", "B11"]).median()
    b, r, n, s1 = [m.select(x).divide(10000) for x in ("B2", "B4", "B8", "B11")]
    bsi = s1.add(r).subtract(n.add(b)).divide(s1.add(r).add(n).add(b)).rename("bsi")
    ndvi = n.subtract(r).divide(n.add(r)).rename("ndvi")
    return bsi, ndvi


def river_zone(ee, geom, radius_m):
    rivers = (ee.FeatureCollection("WWF/HydroSHEDS/v1/FreeFlowingRivers").filterBounds(geom)
              .filter(ee.Filter.gte("UPLAND_SKM", CFG["river_min_upland_km2"])))
    lines = ee.Image(0).paint(rivers, 1).selfMask()
    return lines.focal_max(radius_m, "circle", "meters").unmask(0)


def vectors(ee, mask, geom, scale):
    """Polygons of a binary mask with area (km²) and centroid."""
    fc = mask.selfMask().reduceToVectors(geometry=geom, scale=scale, geometryType="polygon",
                                         eightConnected=True, maxPixels=1e13, tileScale=8)
    fc = fc.map(lambda f: f.set("km2", f.geometry().area(10).divide(1e6),
                                "c", f.geometry().centroid(10).coordinates()))
    fc = fc.filter(ee.Filter.gte("km2", CFG["min_poly_km2"])).limit(200)
    return [{"km2": f["properties"]["km2"], "lon": f["properties"]["c"][0], "lat": f["properties"]["c"][1]}
            for f in fc.getInfo()["features"]]


def ensure_folder(ee, path):
    try:
        ee.data.getAsset(path)
    except ee.EEException:
        ee.data.createAsset({"type": "FOLDER"}, path)


def scan(ee, run_date):
    end = ee.Date(run_date.isoformat()).advance(1, "day")
    r0, s20 = end.advance(-CFG["recent_days"], "day"), end.advance(-CFG["s2_days"], "day")
    py = lambda d: d.advance(-1, "year")
    aoi = (ee.FeatureCollection("USDOS/LSIB_SIMPLE/2017")
           .filter(ee.Filter.eq("country_na", CFG["country"])).geometry())
    jrc = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("occurrence").unmask(0)
    gdw = (ee.Image(0).paint(ee.FeatureCollection(CFG["gdw_reservoirs_asset"]), 1)
           .focal_max(500, "circle", "meters") if CFG.get("gdw_reservoirs_asset") else ee.Image(0))
    dets, skipped = [], []

    # 1) new water over the whole country as ONE batch task (no 5-minute limit), result to a temp asset
    rz = river_zone(ee, aoi, CFG["river_buffer_m"])
    water, _ = s1_water(ee, aoi, r0, end)
    ref = s1_any(ee, aoi, py(r0), py(end)).Or(jrc.gt(CFG["jrc_occurrence_exclude"]))
    changed = water.And(ref.Not()).And(rz)
    label = changed.add(changed.And(gdw)).rename("label").selfMask().toInt()   # 1 new, 2 inside GDW reservoir
    polys = label.reduceToVectors(geometry=aoi, scale=CFG.get("water_scale_m", 30), geometryType="polygon",
                                  eightConnected=True, labelProperty="label", maxPixels=1e13, tileScale=16)
    pts = (polys.map(lambda f: ee.Feature(f.geometry().centroid(10),
                                          {"label": f.get("label"), "km2": f.geometry().area(10).divide(1e6)}))
           .filter(ee.Filter.gte("km2", CFG["min_poly_km2"])))
    folder = f'projects/{os.environ["EE_PROJECT"]}/assets/dams'
    ensure_folder(ee, folder)
    asset = f'{folder}/water_{run_date.isoformat().replace("-", "")}_{dt.datetime.now().strftime("%H%M%S")}'
    task = ee.batch.Export.table.toAsset(collection=pts, description="dams_new_water", assetId=asset)
    task.start()
    print(f"batch task started: {task.id} -> {asset}", flush=True)
    t0 = dt.datetime.now()

    # 2) construction: Sentinel-2 bare soil, only inside the watch zones (planned / suspected dam sites)
    for z in CFG["watch_zones"]:
        g = ee.Geometry.Polygon([z["coords"]])
        try:
            bsi, ndvi = s2_bsi(ee, g, s20, end)
            bsi_ref, _ = s2_bsi(ee, g, py(s20), py(end))
            bare = (bsi.gt(CFG["bsi_new"]).And(ndvi.lt(CFG["ndvi_max"])).And(bsi_ref.lt(CFG["bsi_ref_max"]))
                    .unmask(0))
            found = vectors(ee, bare, g, 20)
            dets.extend({**p, "type": "construction", "name": z["name"]} for p in found)
            print(f"zone {z['name']}: {len(found)} polygons", flush=True)
        except ee.EEException as e:
            print(f"  SKIP zone {z['name']}: {str(e)[:120]}", flush=True)
            skipped.append(z["name"])

    scenes = ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(aoi).filterDate(r0, end).size().getInfo()
    for cp in CFG["width_checkpoints"]:
        try:
            g = ee.Geometry.Point([cp["lon"], cp["lat"]]).buffer(cp["radius_m"])
            now, _ = s1_water(ee, g, r0, end)
            before = s1_any(ee, g, py(r0), py(end))
            rd = lambda im: im.reduceRegion(ee.Reducer.mean(), g, 20).values().get(0)
            a, b = ee.List([rd(now), rd(before)]).getInfo()
        except ee.EEException as e:
            print(f"  SKIP checkpoint {cp['name']}: {str(e)[:120]}", flush=True)
            continue
        if b and b > 0.05 and a is not None and a / b < CFG["levels"]["width_drop_ratio"]:
            dets.append({"type": "width_drop", "lon": cp["lon"], "lat": cp["lat"], "km2": 0,
                         "ratio": round(a / b, 2), "name": cp["name"], "river": cp["river"]})
    # 3) wait for the batch task and read its result
    limit = CFG.get("batch_timeout_min", 240)
    while True:
        st = task.status()
        state = st.get("state")
        mins = (dt.datetime.now() - t0).seconds // 60
        print(f"  batch {state} ({mins} min)", flush=True)
        if state in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        if mins >= limit:
            task.cancel()
            state, st = "TIMEOUT", {"error_message": f"exceeded {limit} min"}
            break
        time.sleep(60)
    if state == "COMPLETED":
        feats = ee.FeatureCollection(asset).sort("km2", False).limit(3000).getInfo()["features"]
        for f in feats:
            lon, lat = f["geometry"]["coordinates"]
            pr = f["properties"]
            det = {"lon": lon, "lat": lat, "km2": pr["km2"], "type": "new_water"}
            if int(pr["label"]) == 2:
                det.update(type="known_growth", known="GDW")
            dets.append(det)
        print(f"new-water polygons: {len(feats)}", flush=True)
        try:
            ee.data.deleteAsset(asset)
        except ee.EEException:
            pass
    else:
        skipped.append(f'new_water: {state} {st.get("error_message", "")}'[:200])
    print(f"skipped: {skipped}", flush=True)
    return dets, scenes, skipped


# ---------------------------------------------------------------- alert logic (pure, testable)
def km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    h = (math.sin((lat2 - lat1) * p / 2) ** 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def near_known(lat, lon):
    r = CFG["known_dam_radius_km"]
    return next((n for n, la, lo in CFG["known_dams"] if km(lat, lon, la, lo) <= r), None)


def in_zone(lat, lon):
    for z in CFG["watch_zones"]:
        xs, ys = [c[0] for c in z["coords"]], [c[1] for c in z["coords"]]
        if min(xs) <= lon <= max(xs) and min(ys) <= lat <= max(ys):
            return z["name"]
    return None


def key_of(det):
    kind = "water" if det["type"] in ("new_water", "known_growth") else det["type"]
    return f'{kind}:{round(det["lat"] / 0.02) * 0.02:.2f},{round(det["lon"] / 0.02) * 0.02:.2f}'


def level_of(a):
    L = CFG["levels"]
    t, area, p = a["type"], a["area_km2"], a["persist"]
    if t == "known_growth":
        return "watch"
    if t == "new_water":
        if area >= L["alarm_water_km2"] and p >= L["alarm_water_persist"]:
            return "alarm"
        return "warning" if area >= L["warning_water_km2"] or a["growing"] else "watch"
    if t == "construction":
        if area >= L["warning_bare_km2"] and (p >= L["warning_bare_persist"] or a["zone"]):
            return "warning"
        return "watch"
    if t == "width_drop":
        return "alarm" if p >= L["width_alarm_persist"] else "watch"
    return "watch"


def update(history, dets, run_date, scenes):
    """Merge one run's detections into history; return (alerts_doc, notifications)."""
    d = run_date.isoformat()
    runs = [r for r in history.get("runs", []) if r != d] + [d]
    history["runs"] = runs[-60:]
    sites = history.setdefault("sites", {})

    merged = {}
    for det in dets:
        if det["type"] == "new_water":
            known = near_known(det["lat"], det["lon"])
            if known:
                det = {**det, "type": "known_growth", "known": known}
        k = key_of(det)
        m = merged.setdefault(k, {**det, "km2": 0.0})
        m["km2"] += det["km2"]
        if det["type"] == "new_water":
            m["type"] = "new_water"

    for k, det in merged.items():
        s = sites.setdefault(k, {"first": d, "series": [], "seen": [], "level": None})
        s.update({k2: det[k2] for k2 in ("type", "lat", "lon", "known", "name", "river", "ratio") if k2 in det})
        s["seen"] = [x for x in s["seen"] if x != d] + [d]
        s["series"] = [x for x in s["series"] if x["d"] != d]
        s["series"].append({"d": d, "water": round(det["km2"], 3) if det["type"] != "construction" else 0,
                            "bare": round(det["km2"], 3) if det["type"] == "construction" else 0})
        s["series"] = s["series"][-24:]
        s["last"] = d

    alerts, notes = [], []
    for k, s in sites.items():
        if s.get("last") != d:
            continue
        seen = set(s["seen"])
        persist = 0
        for r in reversed(runs):
            if r in seen:
                persist += 1
            else:
                break
        ser = s["series"]
        cur = ser[-1]["water"] or ser[-1]["bare"]
        prev = (ser[-2]["water"] or ser[-2]["bare"]) if len(ser) > 1 else 0
        zone = in_zone(s["lat"], s["lon"])
        a = {"type": s["type"], "area_km2": round(cur, 2), "persist": persist,
             "growing": len(ser) > 1 and cur > prev * 1.2, "zone": zone}
        lvl = level_of(a)
        where = s.get("name") or zone or (f'قرب {s["known"]}' if s.get("known") else
                                           f'{s["lat"]:.2f}°N {s["lon"]:.2f}°E')
        note = {"new_water": "جسم مائي جديد على مجرى نهر خارج خط الأساس (العام السابق + JRC).",
                "known_growth": f'تغير في المساحة المغمورة قرب خزان معروف ({s.get("known", "")}).',
                "construction": "تربة مكشوفة جديدة قرب مجرى النهر (حفر/طرق/تجهيز موقع؟)." +
                                (" داخل منطقة سد مخطط." if zone else ""),
                "width_drop": f'نسبة المياه عند نقطة المراقبة {s.get("ratio", "")} من قيمتها في نفس الفترة العام الماضي.'
                }[s["type"]]
        alert = {"id": k, "name": f'{TYPE_AR[s["type"]]} — {where}', "river": s.get("river", "—"),
                 "basin": "—", "lat": round(s["lat"], 4), "lon": round(s["lon"], 4), "level": lvl,
                 "type": s["type"], "area_km2": a["area_km2"], "persist": persist, "first": s["first"],
                 "last": d, "in_gdw": s["type"] == "known_growth",
                 "series": [[x["water"], x["bare"]] for x in ser[-12:]], "note": note}
        alerts.append(alert)
        old = s.get("level")
        if lvl != "watch" and (old is None or LEVEL_RANK[lvl] > LEVEL_RANK.get(old, -1)):
            notes.append(alert)
        s["level"] = lvl

    alerts.sort(key=lambda a: (-LEVEL_RANK[a["level"]], -a["area_km2"]))
    doc = {"generated": d, "scenes": scenes, "source": "مسح Sentinel-1/2 آلي — Google Earth Engine",
           "alerts": alerts}
    return doc, notes


def notify(notes):
    tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat and notes):
        return
    import requests
    lv = {"alarm": "🔴 إنذار", "warning": "🟠 تحذير"}
    for a in notes:
        txt = (f'{lv.get(a["level"], a["level"])}: {a["name"]}\n'
               f'المساحة: {a["area_km2"]} كم² · الاستمرارية: {a["persist"]} مسح\n'
               f'{a["note"]}\nhttps://www.google.com/maps/@{a["lat"]},{a["lon"]},14z/data=!3m1!1e3')
        requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                      json={"chat_id": chat, "text": txt}, timeout=30)


def load(name, default):
    p = os.path.join(DATA, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def selftest():
    h = {}
    base = dt.date(2026, 11, 1)
    for i in range(4):  # a new reservoir growing over four runs, a construction site, a known reservoir
        dets = [{"type": "new_water", "lat": 13.05, "lon": 38.55, "km2": 0.4 + 0.4 * i},
                {"type": "construction", "lat": 10.27, "lon": 36.62, "km2": 0.6},
                {"type": "new_water", "lat": 11.30, "lon": 35.00, "km2": 3.0}]
        doc, notes = update(h, dets, base + dt.timedelta(days=7 * i), 40)
        print(base + dt.timedelta(days=7 * i), [(a["type"], a["level"], a["persist"], a["area_km2"]) for a in doc["alerts"]],
              "notify:", [a["level"] for a in notes])
    lv = {a["type"]: a["level"] for a in doc["alerts"]}
    assert lv == {"new_water": "alarm", "construction": "warning", "known_growth": "watch"}, lv
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="run date YYYY-MM-DD (default: today UTC)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    run_date = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(dt.timezone.utc).date()
    ee = ee_init()
    dets, scenes, skipped = scan(ee, run_date)
    history = load("history.json", {})
    doc, notes = update(history, dets, run_date, scenes)
    if skipped:
        doc["skipped"] = skipped
        doc["source"] += f" — لم يكتمل المسح في {len(skipped)} مربع/منطقة"
    save("history.json", history)
    save("alerts.json", doc)
    print(f"{len(doc['alerts'])} alerts, {len(notes)} new/escalated", flush=True)
    notify(notes)


if __name__ == "__main__":
    sys.exit(main())
