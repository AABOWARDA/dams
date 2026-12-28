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
from watch_common import (ROOT, RADIUS_M, BASE_DAYS, MIN_HA, TYPES, PAGE, jload, dams_list, km_between,
                          picture_box, compose_picture, run_watch)

OUT = os.path.join(ROOT, "data", "watch")
START = "2027-01-01"     # nightly runs before this date stop at once (Earth Engine quota)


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
    """before (baseline median) | after (the image that saw it, else the last 30 days)."""
    from PIL import Image
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    s2 = ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").linkCollection(cs, ["cs_cdf"]).map(lambda i: i.updateMask(i.select("cs_cdf").gte(0.6)))
    pt = ee.Geometry.Point([ch["lon"], ch["lat"]])
    half = picture_box(ch)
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
        data, geo = png(ee, im, ch["lon"], ch["lat"], half)
        ims.append(Image.open(io.BytesIO(data)))
    compose_picture(ims[0], ims[1], geo, ch, dam, b0, b1, after_lab, half, path, "Google Earth Engine")


class GEE:
    name, label = "gee", "Google Earth Engine"

    def __init__(self):
        self.ee = init()

    def prepare(self, dam, b0, b1):
        ee = self.ee
        circ = ee.Geometry.Point([dam["lon"], dam["lat"]]).buffer(RADIUS_M)
        return {"circ": circ, "base": baseline(ee, circ, str(b0), str(b1)), "b0": str(b0), "b1": str(b1)}

    def s2_new(self, ctx, after, before, done):
        return s2_new(self.ee, ctx["circ"], after, before, done)

    def s2_change(self, ctx, im):
        return s2_change(self.ee, ctx["circ"], ctx["base"], im["id"], im["date"])

    def s1_new(self, ctx, after, before, done):
        return s1_new(self.ee, ctx["circ"], after, before, done)

    def s1_change(self, ctx, im):
        return s1_change(self.ee, ctx["circ"], im["id"], im["orb"], ctx["b0"], ctx["b1"], im["date"], ctx["base"])

    def picture(self, ctx, ch, dam, b0, b1, after_id, path):
        picture(self.ee, ch, dam, b0, b1, after_id, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dams", default=""); ap.add_argument("--force", action="store_true"); ap.add_argument("--no-send", action="store_true")
    ap.add_argument("--test", action="store_true", help="write to data/watch/test/ and never send")
    a = ap.parse_args()
    out = OUT
    if a.test:
        out = os.path.join(OUT, "test"); a.no_send = True
    os.makedirs(os.path.join(out, "alerts"), exist_ok=True)
    dams = dams_list(out)
    today = dt.date.today()
    if str(today) < START and not a.force:
        print(f"{today}: nightly watch starts on {START} (Earth Engine quota); nothing done."); return 0
    if a.dams:
        keep = set(a.dams.split(",")); dams = [d for d in dams if d["id"] in keep]
    return run_watch(GEE(), out, a, dams)


if __name__ == "__main__":
    sys.exit(main())
