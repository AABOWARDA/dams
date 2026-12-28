"""Nightly watch around the proposed dams (tab 6).

For each proposed dam (data/dams/proposed.json) a circle of RADIUS_M around its point is checked
for change in every new Sentinel-2 image (Dynamic World probabilities against a 90-day baseline)
and every new Sentinel-1 image (backscatter against the same baseline, same orbit).
A change is first recorded as "first sighting"; it becomes an alert when a second observation
(Sentinel-2 or Sentinel-1, another day, within CONFIRM_DAYS) sees it again. Alerts get a
before/after picture and are sent to Telegram (telegram_notify.py).

Files (data/watch/): dams.json, state.json, alerts.json, alerts/<id>.png, log.txt
Usage: python3 analysis/dam_watch.py [--dams p01,p03] [--force] [--no-send]
"""
import argparse, datetime as dt, io, json, math, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "watch")
RADIUS_M = 5000          # circle around each proposed dam point
BASE_DAYS = 90           # baseline window length, ends at state["baseline_end"] (first day of the month)
CLEAR_MIN = 0.7          # share of the circle that must be clear (Cloud Score+ cs_cdf >= 0.6)
MIN_HA = 0.5             # smallest change kept (Sentinel-2); radar: 1 ha
CONFIRM_DAYS = 30        # a second observation must come within this many days
FIRST_S1_DAYS = 30       # a dam's first run looks at radar of the last 30 days only (S2: the whole 90)
TIME_BUDGET_S = 95 * 60  # stop starting new dams after this; the rest continue next night
START = "2027-01-01"     # nightly runs before this date stop at once (Earth Engine quota)
PAGE = "https://aabowarda.github.io/dams/watch-63518402.html"
TYPES = {1: "bare ground or built", 2: "trees cleared", 3: "new water", 4: "radar change"}


def init():
    import ee
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
    return ee


def retry(fn, tries=4):
    for k in range(tries):
        try:
            return fn()
        except Exception as e:
            if k == tries - 1:
                raise
            print("   retry:", str(e)[:150], flush=True); time.sleep(20 * (k + 1))


def jload(p, default):
    try:
        return json.load(open(p))
    except Exception:
        return default


def dams_list():
    d = json.load(open(os.path.join(ROOT, "data", "dams", "proposed.json")))
    L = d["dams"] if isinstance(d, dict) else d
    out = [{"id": x["id"], "name": x["name"], "basin": x.get("basin"), "purpose": x.get("purpose"),
            "volume_mm3": x.get("volume_mm3"), "hp_mw": x.get("hp_mw"), "lat": x["lat"], "lon": x["lon"],
            "radius_m": RADIUS_M} for x in L if x.get("lat") and x.get("lon")]
    json.dump({"radius_m": RADIUS_M, "source": "data/dams/proposed.json (ministry list)", "dams": out},
              open(os.path.join(OUT, "dams.json"), "w"), ensure_ascii=False, indent=1)
    return out


def km_between(lat1, lon1, lat2, lon2):
    return math.hypot((lon2 - lon1) * 111.32 * math.cos(math.radians((lat1 + lat2) / 2)), (lat2 - lat1) * 110.57)


# ---------------- Earth Engine pieces ----------------
def baseline(ee, circ, b0, b1):
    dw = ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterBounds(circ).filterDate(b0, b1)
    return dw.select(["trees", "crops", "built", "bare", "water"]).mean()


def s2_new(ee, circ, after, before, done):
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    col = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(circ).filterDate(after, before)
           .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 80)).linkCollection(cs, ["cs_cdf"]))
    def clear(i):
        v = i.select("cs_cdf").gte(0.6).unmask(0).reduceRegion(ee.Reducer.mean(), circ, 60, maxPixels=1e8).get("cs_cdf")
        return ee.Feature(None, {"id": i.get("system:index"), "t": i.get("system:time_start"), "clear": v})
    rows = retry(lambda: col.map(clear).getInfo()["features"])
    out = [{"id": r["properties"]["id"], "date": dt.datetime.fromtimestamp(r["properties"]["t"] / 1000, dt.timezone.utc).strftime("%Y-%m-%d"),
            "clear": round(r["properties"]["clear"] or 0, 2)} for r in rows]
    return sorted([r for r in out if r["id"] not in done], key=lambda r: r["date"])


def s2_change(ee, circ, base, img_id, date):
    dwi = ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filter(ee.Filter.eq("system:index", img_id))
    if retry(lambda: dwi.size().getInfo()) == 0:
        return None                                    # Dynamic World not out yet for this image
    d = dwi.first()
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED").filter(ee.Filter.eq("system:index", img_id)).first()
    clear = cs.select("cs_cdf").gte(0.6)
    # same season a year earlier: keeps harvest-bare fields, leaf-off trees and rainy-season ponds out
    t = dt.date.fromisoformat(date)
    ly = baseline(ee, circ, str(t - dt.timedelta(days=410)), str(t - dt.timedelta(days=320)))
    bb = lambda i: i.select("built").add(i.select("bare"))
    bb_new = bb(d)
    # bare/built that was not cropland (harvest) or water (a falling river's sandbars) before
    was_crop = base.select("crops").max(ly.select("crops")).gte(0.4)
    was_water = base.select("water").max(ly.select("water")).gte(0.3)
    c_bare = bb_new.subtract(bb(base).max(bb(ly))).gte(0.35).And(bb_new.gte(0.5)).And(was_crop.Not()).And(was_water.Not())
    c_trees = base.select("trees").gte(0.5).And(ly.select("trees").gte(0.5)).And(d.select("trees").lte(0.2)).And(c_bare.Not())
    c_water = base.select("water").max(ly.select("water")).lte(0.2).And(d.select("water").gte(0.6))
    cls = ee.Image(0).where(c_trees, 2).where(c_bare, 1).where(c_water, 3).updateMask(clear).selfMask().clip(circ).toInt()
    cls = cls.updateMask(cls.connectedPixelCount(100, True).gte(int(MIN_HA * 100)))
    return vectors(ee, cls, circ, 10, MIN_HA)


def s1_new(ee, circ, after, before, done):
    col = (ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(circ).filterDate(after, before)
           .filter(ee.Filter.eq("instrumentMode", "IW"))
           .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH")))
    rows = retry(lambda: col.map(lambda i: ee.Feature(None, {"id": i.get("system:index"), "t": i.get("system:time_start"),
                                                             "orb": i.get("relativeOrbitNumber_start")})).getInfo()["features"])
    out = [{"id": r["properties"]["id"], "orb": r["properties"]["orb"],
            "date": dt.datetime.fromtimestamp(r["properties"]["t"] / 1000, dt.timezone.utc).strftime("%Y-%m-%d")} for r in rows]
    return sorted([r for r in out if r["id"] not in done], key=lambda r: r["date"])


def s1_change(ee, circ, img_id, orb, b0, b1, date, base_dw):
    col = ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(circ).filter(ee.Filter.eq("relativeOrbitNumber_start", orb))
    base = col.filterDate(b0, b1).select(["VV", "VH"]).median()
    t = dt.date.fromisoformat(date)       # same orbit, same season a year earlier: drying fields are not change
    ly = col.filterDate(str(t - dt.timedelta(days=395)), str(t - dt.timedelta(days=335))).select(["VV", "VH"]).median()
    new = col.filter(ee.Filter.eq("system:index", img_id)).first().select(["VV", "VH"])
    dd = new.subtract(base).focalMedian(30, "circle", "meters")
    dl = new.subtract(ly).focalMedian(30, "circle", "meters")
    up = dd.select("VV").gte(3).And(dd.select("VH").gte(3)).And(dl.select("VV").gte(3)).And(dl.select("VH").gte(3))
    down = dd.select("VV").lte(-3).And(dd.select("VH").lte(-3)).And(dl.select("VV").lte(-3)).And(dl.select("VH").lte(-3))
    t1 = dt.date.fromisoformat(date)
    ly_dw = baseline(ee, circ, str(t1 - dt.timedelta(days=410)), str(t1 - dt.timedelta(days=320)))
    river = base_dw.select("water").max(ly_dw.select("water")).gte(0.3)     # a river that rises and falls is not change
    cls = up.Or(down).And(river.Not()).selfMask().multiply(4).clip(circ).toInt()
    cls = cls.updateMask(cls.connectedPixelCount(200, True).gte(100))
    return vectors(ee, cls, circ, 10, 1.0)


def vectors(ee, cls, circ, scale, min_ha):
    v = cls.reduceToVectors(geometry=circ, scale=scale, geometryType="polygon", labelProperty="cls",
                            eightConnected=True, maxPixels=1e9, bestEffort=True)
    v = v.map(lambda f: f.set("area", f.geometry().area(1))).filter(ee.Filter.gte("area", min_ha * 1e4))
    v = v.map(lambda f: f.setGeometry(f.geometry().simplify(15)))
    feats = retry(lambda: v.limit(200, "area", False).getInfo()["features"])
    return feats


def png(ee, img, lon, lat, half_m, px=512):
    dy, dx = half_m / 110540, half_m / (111320 * math.cos(math.radians(lat)))
    return retry(lambda: ee.data.computePixels({
        "expression": img, "fileFormat": "PNG",
        "grid": {"dimensions": {"width": px, "height": px},
                 "affineTransform": {"scaleX": 2 * dx / px, "shearX": 0, "translateX": lon - dx,
                                     "shearY": 0, "scaleY": -2 * dy / px, "translateY": lat + dy},
                 "crsCode": "EPSG:4326"}})), (lon - dx, lat + dy, 2 * dx / px, 2 * dy / px)


def picture(ee, ch, dam, b0, b1, after_id, path):
    """before (baseline median) | after (the image that saw it, else the last 30 days), outline + dam point."""
    from PIL import Image, ImageDraw, ImageFont
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    s2 = ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").linkCollection(cs, ["cs_cdf"]).map(lambda i: i.updateMask(i.select("cs_cdf").gte(0.6)))
    pt = ee.Geometry.Point([ch["lon"], ch["lat"]])
    xs = [c[0] for r in ch["rings"] for c in r]; ys = [c[1] for r in ch["rings"] for c in r]
    ext = max((max(xs) - min(xs)) * 111320 * math.cos(math.radians(ch["lat"])), (max(ys) - min(ys)) * 110540) if xs else 0
    half = max(1000, ext * 0.8)
    vis = dict(bands=["B4", "B3", "B2"], min=0, max=3000, gamma=1.3)
    before = s2.filterBounds(pt).filterDate(b0, b1).median().visualize(**vis)
    if after_id:
        after = ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filter(ee.Filter.eq("system:index", after_id)).first().visualize(**vis)
        after_lab = "After: " + ch["s2_last"]
    else:
        t = dt.date.fromisoformat(ch["last_seen"])
        after = s2.filterBounds(pt).filterDate(str(t - dt.timedelta(days=30)), str(t + dt.timedelta(days=1))).median().visualize(**vis)
        after_lab = "After: 30 days to " + ch["last_seen"]
    ims = []
    for im in (before, after):
        data, (x0, y0, sx, sy) = png(ee, im, ch["lon"], ch["lat"], half)
        ims.append(Image.open(io.BytesIO(data)).convert("RGB"))
    W, H, top = 512, 512, 34
    out = Image.new("RGB", (2 * W + 8, H + top + 28), (18, 28, 46))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)
    except Exception:
        font = small = ImageFont.load_default()
    to_px = lambda lon, lat: ((lon - x0) / sx, (y0 - lat) / sy)
    for k, im in enumerate(ims):
        dr = ImageDraw.Draw(im)
        for ring in ch["rings"]:
            dr.line([to_px(*c) for c in ring], fill=(255, 64, 64), width=3)
        dx_, dy_ = to_px(dam["lon"], dam["lat"])
        if 0 <= dx_ <= W and 0 <= dy_ <= H:
            dr.line([(dx_ - 9, dy_), (dx_ + 9, dy_)], fill=(255, 220, 0), width=3)
            dr.line([(dx_, dy_ - 9), (dx_, dy_ + 9)], fill=(255, 220, 0), width=3)
        out.paste(im, (k * (W + 8), top))
    d = ImageDraw.Draw(out)
    d.text((8, 8), f"Before: {b0} to {b1}", fill=(230, 237, 247), font=font)
    d.text((W + 16, 8), after_lab, fill=(230, 237, 247), font=font)
    d.text((8, H + top + 6), f"{dam['name']} · {TYPES[ch['cls']]} · {ch['area_ha']:.1f} ha · {ch['dist_km']:.1f} km from dam point · red = change, yellow + = dam point · box {2*half/1000:.1f} km",
           fill=(159, 176, 200), font=small)
    out.save(path)


# ---------------- bookkeeping ----------------
def match(state, dam_id, ring_geom, cls, date):
    from shapely.geometry import shape
    best = None
    for ch in state["changes"]:
        if ch["dam"] != dam_id or ch["status"] == "expired":
            continue
        try:
            g = shape({"type": "Polygon", "coordinates": ch["rings"]}).buffer(0)
            ov = g.buffer(0.0015).intersection(ring_geom.buffer(0.0015)).area
        except Exception:
            continue
        if ov > 0 and (best is None or ov > best[1]):
            best = (ch, ov)
    return best[0] if best else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dams", default=""); ap.add_argument("--force", action="store_true"); ap.add_argument("--no-send", action="store_true")
    ap.add_argument("--test", action="store_true", help="write to data/watch/test/ and never send")
    a = ap.parse_args()
    global OUT
    if a.test:
        OUT = os.path.join(OUT, "test"); a.no_send = True
    today = dt.date.today()
    os.makedirs(os.path.join(OUT, "alerts"), exist_ok=True)
    dams = dams_list()
    if str(today) < START and not a.force:
        print(f"{today}: nightly watch starts on {START} (Earth Engine quota); nothing done."); return 0
    if a.dams:
        keep = set(a.dams.split(",")); dams = [d for d in dams if d["id"] in keep]
    ee = init()
    from shapely.geometry import shape
    t_start = time.time()
    state = jload(os.path.join(OUT, "state.json"), None)
    if state is None:
        state = {"baseline_end": str(today - dt.timedelta(days=BASE_DAYS)), "dams": {}, "changes": [], "runs": []}
    month1 = today.replace(day=1)
    # each dam keeps its own baseline end: a dam's first run looks back 90 days, then the baseline
    # moves to the first of each month
    for ds0 in state["dams"].values():
        ds0.setdefault("baseline_end", state["baseline_end"])
        if dt.date.fromisoformat(ds0["baseline_end"]) < month1:
            ds0["baseline_end"] = str(month1)
    alerts = jload(os.path.join(OUT, "alerts.json"), {"alerts": []})
    new_alerts, n_img, n_s1, n_err, left = [], 0, 0, 0, []
    for dam in dams:
        if time.time() - t_start > TIME_BUDGET_S:
            left.append(dam["id"]); continue
        first_run = dam["id"] not in state["dams"]   # this dam's first night: its old changes go in one summary
        ds = state["dams"].setdefault(dam["id"], {"s2_done": [], "s1_done": [],
                                                  "baseline_end": str(today - dt.timedelta(days=BASE_DAYS))})
        b1 = dt.date.fromisoformat(ds["baseline_end"]); b0 = b1 - dt.timedelta(days=BASE_DAYS)
        circ = ee.Geometry.Point([dam["lon"], dam["lat"]]).buffer(RADIUS_M)
        base = baseline(ee, circ, str(b0), str(b1))
        obs = []                                     # (date, sensor, image id, features)
        for im in s2_new(ee, circ, str(b1), str(today + dt.timedelta(days=1)), set(ds["s2_done"])):
            if im["clear"] < CLEAR_MIN:
                ds["s2_done"].append(im["id"]); continue
            try:
                feats = s2_change(ee, circ, base, im["id"], im["date"])
            except Exception as e:
                print("   S2", im["id"], "failed:", str(e)[:150]); n_err += 1; continue
            if feats is None:
                if (today - dt.date.fromisoformat(im["date"])).days > 10:
                    ds["s2_done"].append(im["id"])
                continue
            ds["s2_done"].append(im["id"]); n_img += 1
            obs.append((im["date"], "S2", im["id"], feats))
        s1_from = max(b1, today - dt.timedelta(days=FIRST_S1_DAYS)) if first_run else b1
        for im in s1_new(ee, circ, str(s1_from), str(today + dt.timedelta(days=1)), set(ds["s1_done"])):
            try:
                feats = s1_change(ee, circ, im["id"], im["orb"], str(b0), str(b1), im["date"], base)
            except Exception as e:
                print("   S1", im["id"], "failed:", str(e)[:150]); n_err += 1; continue
            ds["s1_done"].append(im["id"]); n_s1 += 1
            if sum(f["properties"]["area"] for f in feats) > 0.1 * math.pi * RADIUS_M ** 2:
                feats = []                                   # widespread: wet soil or flooding, not a site
            obs.append((im["date"], "S1", im["id"], feats))
        ds["s2_done"] = ds["s2_done"][-60:]; ds["s1_done"] = ds["s1_done"][-60:]
        for date, sensor, img_id, feats in sorted(obs, key=lambda o: o[0]):
            for f in feats:
                g = shape(f["geometry"]).buffer(0)
                if g.is_empty:
                    continue
                if g.geom_type == "MultiPolygon":
                    g = max(g.geoms, key=lambda q: q.area)
                cls = int(f["properties"]["cls"]); area = f["properties"]["area"] / 1e4
                c = g.centroid
                ch = match(state, dam["id"], g, cls, date)
                if ch is None:
                    ch = {"id": f"{dam['id']}-{date.replace('-', '')}-{len(state['changes']) + 1}", "dam": dam["id"], "cls": cls,
                          "sensor": sensor, "first_seen": date, "last_seen": date, "seen": [[date, sensor]], "area_ha": round(area, 2),
                          "lat": round(c.y, 5), "lon": round(c.x, 5), "dist_km": round(km_between(dam["lat"], dam["lon"], c.y, c.x), 2),
                          "rings": [[[round(x, 5), round(y, 5)] for x, y in g.exterior.coords]], "status": "first",
                          "s2_id": img_id if sensor == "S2" else None, "s2_last": date if sensor == "S2" else None}
                    state["changes"].append(ch)
                    continue
                if [date, sensor] not in ch["seen"]:
                    ch["seen"].append([date, sensor])
                ch["last_seen"] = max(ch["last_seen"], date)
                if sensor == "S2":
                    ch["s2_id"], ch["s2_last"] = img_id, date
                    if ch["cls"] == 4:
                        ch["cls"] = cls                     # an optical sighting names the kind of change
                if area > ch["area_ha"]:
                    ch["area_ha"] = round(area, 2)
                    ch["rings"] = [[[round(x, 5), round(y, 5)] for x, y in g.exterior.coords]]
                days = sorted({dt.date.fromisoformat(s[0]) for s in ch["seen"]})
                ok = any((b - a).days <= CONFIRM_DAYS for a, b in zip(days, days[1:]))   # two sightings within 30 days
                grown = ch["status"] == "alerted" and ch["area_ha"] >= 2 * ch.get("alerted_ha", 1e9)
                if (ch["status"] == "first" and ok) or grown:
                    ch["status"] = "alerted"; ch["alerted_ha"] = ch["area_ha"]; ch["confirmed"] = date
                    aid = ch["id"] + ("-g" + date.replace("-", "") if grown else "")
                    path = os.path.join(OUT, "alerts", aid + ".png")
                    try:
                        picture(ee, ch, dam, str(b0), str(b1), ch.get("s2_id"), path)
                        img = os.path.relpath(path, ROOT)
                    except Exception as e:
                        print("   picture failed:", str(e)[:150]); img = None
                    al = {"id": aid, "change": ch["id"], "dam_id": dam["id"], "dam": dam["name"], "basin": dam["basin"],
                          "type": TYPES[ch["cls"]], "area_ha": ch["area_ha"], "lat": ch["lat"], "lon": ch["lon"],
                          "dist_km": ch["dist_km"], "first_seen": ch["first_seen"], "confirmed": date,
                          "seen": ch["seen"], "baseline": [str(b0), str(b1)], "img": img, "grown": grown,
                          "initial": first_run, "sent": False}
                    new_alerts.append(al)
        print(f"{dam['id']} {dam['name']}: S2 {sum(1 for o in obs if o[1]=='S2')} · S1 {sum(1 for o in obs if o[1]=='S1')} · alerts so far {len(new_alerts)}", flush=True)
        json.dump(state, open(os.path.join(OUT, "state.json"), "w"), separators=(",", ":"))   # keep work if the job is stopped
    for ch in state["changes"]:
        if ch["status"] == "first" and (today - dt.date.fromisoformat(ch["last_seen"])).days > CONFIRM_DAYS:
            ch["status"] = "expired"
    if left:
        print(f"time budget reached; {len(left)} dams wait for the next run: {','.join(left)}")
    if not a.no_send:
        from telegram_notify import send_alerts
        send_alerts([x for x in new_alerts if x["initial"]], True, PAGE)
        send_alerts([x for x in new_alerts if not x["initial"]], False, PAGE)
    alerts["alerts"] = new_alerts + alerts["alerts"]
    alerts["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    alerts["first_sightings"] = [{k: c[k] for k in ("id", "dam", "cls", "first_seen", "last_seen", "area_ha", "lat", "lon", "dist_km", "status")}
                                 for c in state["changes"] if c["status"] in ("first", "expired")][-300:]
    state["runs"] = (state["runs"] + [{"date": str(today), "s2": n_img, "s1": n_s1, "alerts": len(new_alerts),
                                       "dams": len(dams) - len(left), "errors": n_err}])[-60:]
    json.dump(state, open(os.path.join(OUT, "state.json"), "w"), separators=(",", ":"))
    json.dump(alerts, open(os.path.join(OUT, "alerts.json"), "w"), ensure_ascii=False, indent=1)
    print(f"done: {n_img} S2 images, {n_s1} S1 images, {len(new_alerts)} new alerts")


if __name__ == "__main__":
    sys.exit(main())
