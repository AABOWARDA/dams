"""Shared parts of the proposed-dams watch (tab 6), used by both engines:
dam_watch.py (Google Earth Engine) and dam_watch_pc.py (Microsoft Planetary Computer).

An engine is an object with:
  name, label                      "gee" / "pc", shown name ("Google Earth Engine", ...)
  prepare(dam, b0, b1) -> ctx      per dam, before its images
  s2_new(ctx, after, before, done) -> [{"id", "date", "clear"}]
  s2_change(ctx, im) -> None (try again later) or [feature]
  s1_new(ctx, after, before, done) -> [{"id", "date", "orb"}]
  s1_change(ctx, im) -> [feature]
  picture(ctx, ch, dam, b0, b1, after_id, path)
A feature is {"geometry": GeoJSON polygon in lon/lat, "properties": {"cls": 1-4, "area": m2}}.
run_watch(engine, out_dir, args) does the rest: state, confirmation, alerts, Telegram.
"""
import datetime as dt, json, math, os, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RADIUS_M = 5000          # circle around each proposed dam point
BASE_DAYS = 90           # baseline window length (ends at the dam's baseline_end, the first of the month)
CLEAR_MIN = 0.7          # share of the circle that must be clear
MIN_HA = 0.5             # smallest optical change kept; radar: 1 ha
CONFIRM_DAYS = 30        # a second observation must come within this many days
FIRST_S1_DAYS = 30       # a dam's first run looks at radar of the last 30 days only (optical: the whole 90)
TIME_BUDGET_S = 95 * 60  # stop starting new dams after this; the rest continue next night
PAGE = "https://aabowarda.github.io/dams/watch-63518402.html"
TYPES = {1: "bare ground or built", 2: "trees cleared", 3: "new water", 4: "radar change"}


def jload(p, default):
    try:
        return json.load(open(p))
    except Exception:
        return default


def dams_list(out_dir=None):
    d = json.load(open(os.path.join(ROOT, "data", "dams", "proposed.json")))
    L = d["dams"] if isinstance(d, dict) else d
    out = [{"id": x["id"], "name": x["name"], "basin": x.get("basin"), "purpose": x.get("purpose"),
            "volume_mm3": x.get("volume_mm3"), "hp_mw": x.get("hp_mw"), "lat": x["lat"], "lon": x["lon"],
            "radius_m": RADIUS_M} for x in L if x.get("lat") and x.get("lon")]
    if out_dir:
        json.dump({"radius_m": RADIUS_M, "source": "data/dams/proposed.json (ministry list)", "dams": out},
                  open(os.path.join(out_dir, "dams.json"), "w"), ensure_ascii=False, indent=1)
    return out


def km_between(lat1, lon1, lat2, lon2):
    return math.hypot((lon2 - lon1) * 111.32 * math.cos(math.radians((lat1 + lat2) / 2)), (lat2 - lat1) * 110.57)


def picture_box(ch):
    """Half-size in metres of the picture box around a change."""
    xs = [c[0] for r in ch["rings"] for c in r]; ys = [c[1] for r in ch["rings"] for c in r]
    ext = max((max(xs) - min(xs)) * 111320 * math.cos(math.radians(ch["lat"])), (max(ys) - min(ys)) * 110540) if xs else 0
    return max(1000, ext * 0.8)


def compose_picture(before, after, geo, ch, dam, b0, b1, after_lab, half, path, source):
    """before | after (PIL RGB, 512 px, lon/lat grid geo=(x0, y0, sx, sy)), change outline and dam point."""
    from PIL import Image, ImageDraw, ImageFont
    x0, y0, sx, sy = geo
    W, H, top = 512, 512, 34
    out = Image.new("RGB", (2 * W + 8, H + top + 28), (18, 28, 46))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)
    except Exception:
        font = small = ImageFont.load_default()
    to_px = lambda lon, lat: ((lon - x0) / sx, (y0 - lat) / sy)
    for k, im in enumerate((before, after)):
        im = im.convert("RGB").resize((W, H))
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
    d.text((8, H + top + 6), f"{dam['name']} · {TYPES[ch['cls']]} · {ch['area_ha']:.1f} ha · {ch['dist_km']:.1f} km from dam point · "
                             f"red = change, + = dam point · box {2*half/1000:.1f} km · {source}",
           fill=(159, 176, 200), font=small)
    out.save(path)


def match(state, dam_id, ring_geom):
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


def run_watch(eng, out_dir, a, dams):
    """The nightly loop for one engine. a: parsed args (no_send). dams: the dams to check."""
    from shapely.geometry import shape
    today = dt.date.today()
    os.makedirs(os.path.join(out_dir, "alerts"), exist_ok=True)
    t_start = time.time()
    state = jload(os.path.join(out_dir, "state.json"), None)
    if state is None:
        state = {"baseline_end": str(today - dt.timedelta(days=BASE_DAYS)), "dams": {}, "changes": [], "runs": []}
    month1 = today.replace(day=1)
    # each dam keeps its own baseline end: its first run looks back 90 days, then the baseline moves to the 1st of each month
    for ds0 in state["dams"].values():
        ds0.setdefault("baseline_end", state["baseline_end"])
        if dt.date.fromisoformat(ds0["baseline_end"]) < month1:
            ds0["baseline_end"] = str(month1)
    alerts = jload(os.path.join(out_dir, "alerts.json"), {"alerts": []})
    new_alerts, n_img, n_s1, n_err, left, n_first = [], 0, 0, 0, [], 0
    for dam in dams:
        if time.time() - t_start > TIME_BUDGET_S:
            left.append(dam["id"]); continue
        t_dam = time.time()
        first_run = dam["id"] not in state["dams"]   # this dam's first night: its old changes go in one summary
        n_first += first_run
        ds = state["dams"].setdefault(dam["id"], {"s2_done": [], "s1_done": [],
                                                  "baseline_end": str(today - dt.timedelta(days=BASE_DAYS))})
        b1 = dt.date.fromisoformat(ds["baseline_end"]); b0 = b1 - dt.timedelta(days=BASE_DAYS)
        try:
            ctx = eng.prepare(dam, b0, b1)
        except Exception as e:
            print(f"{dam['id']}: baseline failed: {str(e)[:200]}", flush=True); n_err += 1
            if first_run:
                state["dams"].pop(dam["id"], None)
            continue
        obs = []                                     # (date, sensor, image id, features)
        end = str(today + dt.timedelta(days=1))
        for im in eng.s2_new(ctx, str(b1), end, set(ds["s2_done"])):
            if im["clear"] < CLEAR_MIN:
                ds["s2_done"].append(im["id"]); continue
            try:
                feats = eng.s2_change(ctx, im)
            except Exception as e:
                print("   S2", im["id"], "failed:", str(e)[:200], flush=True); n_err += 1; continue
            if feats is None:
                if (today - dt.date.fromisoformat(im["date"])).days > 10:
                    ds["s2_done"].append(im["id"])
                continue
            ds["s2_done"].append(im["id"]); n_img += 1
            ds.setdefault("s2_clear", []).append(im["date"])
            obs.append((im["date"], "S2", im["id"], feats))
        s1_from = max(b1, today - dt.timedelta(days=FIRST_S1_DAYS)) if first_run else b1
        for im in eng.s1_new(ctx, str(s1_from), end, set(ds["s1_done"])):
            try:
                feats = eng.s1_change(ctx, im)
            except Exception as e:
                print("   S1", im["id"], "failed:", str(e)[:200], flush=True); n_err += 1; continue
            ds["s1_done"].append(im["id"]); n_s1 += 1
            if sum(f["properties"]["area"] for f in feats) > 0.1 * math.pi * RADIUS_M ** 2:
                feats = []                                   # widespread: wet soil or flooding, not a site
            obs.append((im["date"], "S1", im["id"], feats))
        ds["s2_done"] = ds["s2_done"][-60:]; ds["s1_done"] = ds["s1_done"][-60:]
        ds["s2_clear"] = sorted(set(ds.get("s2_clear", [])))[-60:]
        for date, sensor, img_id, feats in sorted(obs, key=lambda o: o[0]):
            for f in feats:
                g = shape(f["geometry"]).buffer(0)
                if g.is_empty:
                    continue
                if g.geom_type == "MultiPolygon":
                    g = max(g.geoms, key=lambda q: q.area)
                cls = int(f["properties"]["cls"]); area = f["properties"]["area"] / 1e4
                c = g.centroid
                ch = match(state, dam["id"], g)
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
                ok = any((y - x).days <= CONFIRM_DAYS for x, y in zip(days, days[1:]))   # two sightings within 30 days
                grown = ch["status"] == "alerted" and ch["area_ha"] >= 2 * ch.get("alerted_ha", 1e9)
                if ch["cls"] == 4 and not grown:
                    # radar alone counts only while clouds hide the ground: if two or more clear optical images
                    # of this circle came in the same weeks and none saw it, it is moisture or season, not a site
                    t0 = str(dt.date.fromisoformat(ch["first_seen"]) - dt.timedelta(days=10))
                    if sum(1 for d in ds["s2_clear"] if t0 <= d <= date) >= 2:
                        ok = False
                if (ch["status"] == "first" and ok) or grown:
                    ch["status"] = "alerted"; ch["alerted_ha"] = ch["area_ha"]; ch["confirmed"] = date
                    aid = ("" if eng.name == "gee" else eng.name + "-") + ch["id"] + ("-g" + date.replace("-", "") if grown else "")
                    path = os.path.join(out_dir, "alerts", aid + ".png")
                    try:
                        eng.picture(ctx, ch, dam, str(b0), str(b1), ch.get("s2_id"), path)
                        img = os.path.relpath(path, ROOT)
                    except Exception as e:
                        print("   picture failed:", str(e)[:200], flush=True); img = None
                    new_alerts.append({"id": aid, "change": ch["id"], "dam_id": dam["id"], "dam": dam["name"], "basin": dam["basin"],
                                       "type": TYPES[ch["cls"]], "area_ha": ch["area_ha"], "lat": ch["lat"], "lon": ch["lon"],
                                       "dist_km": ch["dist_km"], "first_seen": ch["first_seen"], "confirmed": date,
                                       "seen": ch["seen"], "baseline": [str(b0), str(b1)], "img": img, "grown": grown,
                                       "initial": first_run, "sent": False, "engine": eng.name, "source": eng.label})
        print(f"{dam['id']} {dam['name']}: S2 {sum(1 for o in obs if o[1]=='S2')} · S1 {sum(1 for o in obs if o[1]=='S1')} · "
              f"alerts so far {len(new_alerts)} · {time.time() - t_dam:.0f} s", flush=True)
        json.dump(state, open(os.path.join(out_dir, "state.json"), "w"), separators=(",", ":"))   # keep work if the job is stopped
    for ch in state["changes"]:
        if ch["status"] == "first" and (today - dt.date.fromisoformat(ch["last_seen"])).days > CONFIRM_DAYS:
            ch["status"] = "expired"
    if left:
        print(f"time budget reached; {len(left)} dams wait for the next run: {','.join(left)}")
    if not a.no_send:
        from telegram_notify import send_alerts
        send_alerts([x for x in new_alerts if x["initial"]], True, PAGE, n_first, eng.label)
        send_alerts([x for x in new_alerts if not x["initial"]], False, PAGE)
    alerts["alerts"] = new_alerts + alerts["alerts"]
    alerts["engine"] = eng.name; alerts["source"] = eng.label
    alerts["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    alerts["first_sightings"] = [{k: c[k] for k in ("id", "dam", "cls", "first_seen", "last_seen", "area_ha", "lat", "lon", "dist_km", "status")}
                                 for c in state["changes"] if c["status"] in ("first", "expired")][-300:]
    state["runs"] = (state["runs"] + [{"date": str(today), "s2": n_img, "s1": n_s1, "alerts": len(new_alerts),
                                       "dams": len(dams) - len(left), "errors": n_err,
                                       "minutes": round((time.time() - t_start) / 60, 1)}])[-60:]
    json.dump(state, open(os.path.join(out_dir, "state.json"), "w"), separators=(",", ":"))
    json.dump(alerts, open(os.path.join(out_dir, "alerts.json"), "w"), ensure_ascii=False, indent=1)
    print(f"done: {n_img} S2 images, {n_s1} S1 images, {len(new_alerts)} new alerts, {n_err} errors, "
          f"{(time.time() - t_start) / 60:.1f} min")
    return 0
