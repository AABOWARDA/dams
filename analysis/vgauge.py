"""
Virtual gauges for reservoirs (Mekong Dam Monitor style), on Earth Engine.

For each reservoir in data/vgauge/reservoirs.json:
 1. Outline: water ever seen (JRC 1984-2021 max extent) or water in >=30 % of Dynamic World
    scenes in any of the last 3 years, inside the bbox; the polygons that touch the seed point
    (2 km buffer), grown by 500 m so a rise above the highest water seen is still covered.
 2. Area-elevation-volume table, 1 m steps, from the DEM inside the outline:
    A(h) = area with DEM <= h,  V(h) = sum of A over 1 m steps.
    SRTM (Feb 2000) sees the valley floor of reservoirs filled after 2000 (GERD, Tekeze, Merowe,
    Gibe III); for older ones it sees the 2000 water surface, so the table starts there.
 3. Monthly water from Dynamic World (water in >= 50 % of the month's clear scenes), only for
    months whose scenes cover >= 90 % of the outline:
      level_area  = h where A(h) equals the water area
      level_shore = median DEM of the land pixels touching the water (shoreline method)
      volume      = V(level_area)
 4. Sentinel-1 radar (every 6-12 days, sees through cloud): each day's VV mosaic over the outline,
    smoothed (50 m median), water = VV below an Otsu threshold found inside the outline (kept
    between -24 and -12 dB, else -18 dB); only days covering >= 90 % of the outline.
    level and volume from the same table as above -> "s1" list in the output.
Output: data/vgauge/<key>.json
"""
import datetime as dt, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "vgauge")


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
            print(f"  retry {k + 1}: {str(e)[:160]}", flush=True)
            time.sleep(5 * 2 ** k)


def otsu(ee, hist):
    """Otsu threshold from an ee histogram dictionary (bucketMeans, histogram), server side."""
    h = ee.Dictionary(hist)
    counts = ee.Array(h.get("histogram")); means = ee.Array(h.get("bucketMeans"))
    size = means.length().get([0])
    total = counts.reduce(ee.Reducer.sum(), [0]).get([0])
    tsum = means.multiply(counts).reduce(ee.Reducer.sum(), [0]).get([0])
    mean = tsum.divide(total)

    def bss(i):
        ac = counts.slice(0, 0, i); a_n = ac.reduce(ee.Reducer.sum(), [0]).get([0])
        a_mean = means.slice(0, 0, i).multiply(ac).reduce(ee.Reducer.sum(), [0]).get([0]).divide(a_n)
        b_n = total.subtract(a_n); b_mean = tsum.subtract(a_n.multiply(a_mean)).divide(b_n)
        return a_n.multiply(a_mean.subtract(mean).pow(2)).add(b_n.multiply(b_mean.subtract(mean).pow(2)))
    idx = ee.List.sequence(1, size.subtract(1))
    return means.slice(0, 1, size).sort(idx.map(bss)).get([-1])


def s1_series(ee, outline, start, A, V, h0, sc=30, window=1, min_cover=0.9):
    """window > 1: mosaic the passes of each `window`-day bin, for reservoirs longer than one radar swath."""
    col = (ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(outline)
           .filter(ee.Filter.eq("instrumentMode", "IW"))
           .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
           .filterDate(f"{start[0]}-{start[1]:02d}-01", dt.date.today().isoformat()).select("VV"))
    ts = retry(lambda: col.aggregate_array("system:time_start").getInfo())
    days = sorted({dt.datetime.utcfromtimestamp(t / 1000).date().isoformat() for t in ts})
    if window > 1:
        t0 = dt.date(2014, 10, 3)
        bins = sorted({(dt.date.fromisoformat(d) - t0).days // window for d in days})
        days = [(t0 + dt.timedelta(days=b * window)).isoformat() for b in bins]
    tot = retry(lambda: outline.area(100).getInfo())

    def one(day):
        d = ee.Date(day)
        img = col.filterDate(d, d.advance(window, "day")).sort("system:time_start", False).mosaic()
        vv = img.focalMedian(50, "circle", "meters").rename("vv")
        hist = vv.reduceRegion(ee.Reducer.histogram(255, 0.1), outline, scale=60, maxPixels=1e10, tileScale=4, bestEffort=True).get("vv")
        thr = ee.Number(ee.Algorithms.If(hist, otsu(ee, hist), -18))
        thr = ee.Number(ee.Algorithms.If(thr.gt(-24).And(thr.lt(-12)), thr, -18))
        water = vv.lt(thr).rename("w")
        pa = ee.Image.pixelArea()
        out = ee.Image.cat([water.multiply(pa).rename("wa"), vv.mask().reduce(ee.Reducer.min()).multiply(pa).rename("ca")])
        s = out.reduceRegion(ee.Reducer.sum(), outline, scale=sc, maxPixels=1e11, tileScale=4)
        return ee.Dictionary({"thr": thr}).combine(s)

    def run(day):
        try:
            return day, retry(lambda: one(day).getInfo())
        except Exception as e:
            return day, {"error": str(e)[:120]}
    out = []
    with ThreadPoolExecutor(8) as ex:
        for day, d in ex.map(run, days):
            if "error" in d or d.get("wa") is None:
                continue
            cov = (d.get("ca") or 0) / tot
            wa = d["wa"] / 1e6
            rec = {"date": day, "cover": round(cov, 3), "area_km2": round(wa, 2), "thr": round(d["thr"], 2)}
            if cov >= min_cover and wa > 0:
                k = next((i for i, x in enumerate(A) if x >= wa), None)
                if k is not None and k > 0:
                    f = (wa - A[k - 1]) / max(A[k] - A[k - 1], 1e-9)
                    rec.update(level_area=round(h0 + k - 1 + f, 2), vol_mcm=round(V[k - 1] + f * (V[k] - V[k - 1]), 1))
            out.append(rec)
    return out


def months(start, end):
    y, m = start
    out = []
    while (y, m) <= end:
        out.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def run(r, ee):
    key = r["key"]
    bbox = ee.Geometry.Rectangle(r["bbox"])
    auto = r.get("seed") == "auto"   # no seed point: take the largest water body near the dam, and the largest piece after each cut
    if not auto:
        seed = ee.Geometry.Point([r["seed"][1], r["seed"][0]]).buffer(r.get("seed_m", 2000))
    sc_out = r.get("scale_outline", 60)
    sc = r.get("scale", 30)
    dem = ee.Image("USGS/SRTMGL1_003").select("elevation") if r.get("dem", "SRTM") == "SRTM" else ee.ImageCollection("COPERNICUS/DEM/GLO30").select("DEM").mosaic()
    dw = ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterBounds(bbox).select("label")
    # 1. outline
    jrc = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("max_extent").unmask(0)
    now = dt.date.today()
    recent = [dw.filterDate(f"{y}-01-01", f"{y + 1}-01-01").map(lambda i: i.eq(0)).mean().unmask(0).gte(0.3).rename("w").toByte() for y in range(now.year - 3, now.year + 1)]
    wmax = ee.ImageCollection(recent + [jrc.gt(0).rename("w").toByte()]).max().selfMask()
    vec = wmax.reduceToVectors(geometry=bbox, scale=sc_out, geometryType="polygon", eightConnected=True, maxPixels=1e10, bestEffort=True)
    def keep(geom):
        fc = ee.FeatureCollection(geom.geometries().map(lambda g: ee.Feature(ee.Geometry(g), {"a": ee.Geometry(g).area(100)})))
        return ee.Feature(fc.sort("a", False).first()).geometry() if auto else fc.filterBounds(seed).geometry(30)
    if auto:
        near = ee.Geometry.Point([r["dam"][1], r["dam"][0]]).buffer(r.get("near_m", 15000))
        seed = keep(vec.filterBounds(near).geometry(30))
    if r.get("debug"):
        dbg = ee.Dictionary({"vectors_in_bbox": vec.size(), "vectors_at_seed": vec.filterBounds(seed).size(),
                             "water_at_seed": wmax.unmask(0).reduceRegion(ee.Reducer.max(), seed, 30, bestEffort=True).get("w"),
                             "jrc_at_seed": jrc.reduceRegion(ee.Reducer.max(), seed, 30, bestEffort=True).get("max_extent"),
                             "dw_images": dw.filterBounds(seed).size()})
        print(f"{key}: debug {retry(lambda: dbg.getInfo())}", flush=True)
    outline = vec.filterBounds(seed).geometry(30).buffer(500, 60)
    if r.get("dam"):   # cut the water at the dam, keep the part with the seed (drops the river and any reservoir downstream)
        cut = ee.Geometry.Point([r["dam"][1], r["dam"][0]]).buffer(r.get("cut_m", 1000))
        outline = keep(outline.difference(cut, 30))
    op = r.get("open_m", 650)
    if op:   # morphological opening: shrink, keep the piece with the seed, grow back inside the old outline.
        # river channels (and the water below the dam) are narrower than 2*op and drop off; the lake body stays
        shr = outline.buffer(-op, 50)
        outline = keep(shr).buffer(op + 100, 50).intersection(outline, 30)
    info = retry(lambda: ee.Dictionary({"area_km2": outline.area(100).divide(1e6), "geom": outline.simplify(120), "fine": outline.simplify(30)}).getInfo())
    print(f"{key}: outline {info['area_km2']:.0f} km2", flush=True)
    # use the outline as a fixed geometry from here on, so the vectorising and the dam cut are not redone for every month
    outline = ee.Geometry(info.pop("fine"))
    # 2. area-elevation-volume table
    hist = retry(lambda: ee.Image.pixelArea().addBands(dem.toInt()).reduceRegion(
        ee.Reducer.sum().group(groupField=1, groupName="h"), outline, scale=30, maxPixels=1e11, tileScale=4).getInfo())
    rows = sorted((int(g["h"]), g["sum"]) for g in hist["groups"])
    h0, h1 = rows[0][0], rows[-1][0]
    area = {h: a for h, a in rows}
    A, V, cumA, cumV = [], [], 0.0, 0.0
    for h in range(h0, h1 + 1):
        cumA += area.get(h, 0.0)
        cumV += cumA * 1.0          # one metre slab of the area at or below h
        A.append(cumA / 1e6); V.append(cumV / 1e6)   # km2, million m3
    aev = {"h0": h0, "step_m": 1, "area_km2": [round(x, 3) for x in A], "vol_mcm": [round(x, 2) for x in V]}
    # 3. monthly water area and levels
    land_dem = dem.rename("z")
    def month(ym):
        y, m = ym
        a = ee.Date.fromYMD(y, m, 1)
        col = dw.filterDate(a, a.advance(1, "month"))
        share = col.map(lambda i: i.eq(0)).mean()
        n = col.count()
        water = share.gte(0.5).unmask(0).rename("w")
        cover = n.gt(0).unmask(0).rename("c")
        shore = water.Not().And(water.focalMax(1, "square", "pixels")).selfMask()   # land pixels next to water
        img = ee.Image.cat([water.multiply(ee.Image.pixelArea()).rename("wa"), cover.multiply(ee.Image.pixelArea()).rename("ca"), ee.Image.pixelArea().rename("pa")])
        s = img.reduceRegion(ee.Reducer.sum(), outline, scale=sc, maxPixels=1e11, tileScale=4)
        z = land_dem.updateMask(shore).reduceRegion(ee.Reducer.percentile([25, 50, 75]), outline, scale=sc, maxPixels=1e11, tileScale=4)
        return ee.Dictionary({"y": y, "m": m, "n": col.size()}).combine(s).combine(z)
    start = tuple(r.get("start", [2017, 1]))
    end = (now.year, now.month)
    out = []
    def one(ym):
        try:
            return retry(lambda: month(ym).getInfo())
        except Exception as e:
            return {"y": ym[0], "m": ym[1], "error": str(e)[:160]}
    with ThreadPoolExecutor(6) as ex:
        for d in ex.map(one, months(start, end)):
            out.append(d)
    series = []
    for d in out:
        if "error" in d or not d.get("pa"):
            series.append({"date": f"{d['y']}-{d['m']:02d}", "skip": d.get("error", "no data")}); continue
        cov = (d.get("ca") or 0) / d["pa"]
        wa = (d.get("wa") or 0) / 1e6
        rec = {"date": f"{d['y']}-{d['m']:02d}", "scenes": d.get("n"), "cover": round(cov, 3), "area_km2": round(wa, 2),
               "shore_p25": d.get("z_p25"), "shore_p50": d.get("z_p50"), "shore_p75": d.get("z_p75")}
        if cov >= min_cover and wa > 0:
            k = next((i for i, x in enumerate(A) if x >= wa), None)
            if k is not None and k > 0:
                f = (wa - A[k - 1]) / max(A[k] - A[k - 1], 1e-9)
                lev = h0 + k - 1 + f
                rec.update(level_area=round(lev, 2), vol_mcm=round(V[k - 1] + f * (V[k] - V[k - 1]), 1))
            elif k is None:
                rec["note"] = "area above the table (outline too small)"
        series.append(rec)
    res = dict(key=key, name=r["name"], country=r["country"], seed=r["seed"], dem=r.get("dem", "SRTM"), fsl=r.get("fsl"), capacity_mcm=r.get("capacity_mcm"),
               outline_km2=round(info["area_km2"], 1), outline=info["geom"], aev=aev, series=series,
               generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"))
    if r.get("capacity_mcm"):
        k = next((i for i, x in enumerate(V) if x >= r["capacity_mcm"]), None)
        res["fsl_from_capacity"] = h0 + k if k is not None else None
    if r.get("fsl") and h0 <= r["fsl"] <= h1:
        res["vol_at_fsl_mcm"] = V[r["fsl"] - h0]; res["area_at_fsl_km2"] = A[r["fsl"] - h0]
    if r.get("s1", True):
        res["s1"] = s1_series(ee, outline, start, A, V, h0, window=r.get("s1_window_days", 1), min_cover=r.get("s1_min_cover", 0.9))
        n1 = sum(1 for x in res["s1"] if "level_area" in x)
        print(f"{key}: Sentinel-1 {len(res['s1'])} days, {n1} with a level", flush=True)
    json.dump(res, open(os.path.join(DATA, f"{key}.json"), "w"), separators=(",", ":"))
    ok = [s for s in series if "level_area" in s]
    print(f"{key}: table {h0}-{h1} m, {len(ok)} of {len(series)} months with a level", flush=True)


if __name__ == "__main__":
    ee = init()
    req = json.load(open(os.path.join(DATA, "request.json")))
    R = {r["key"]: r for r in json.load(open(os.path.join(DATA, "reservoirs.json")))["reservoirs"]}
    keys = req.get("keys") or list(R)
    errs = []
    for k in keys:
        try:
            run(R[k], ee)
        except Exception as e:
            print(f"{k}: FAILED {str(e)[:300]}", flush=True); errs.append(k)
    if errs:
        print("failed:", errs)
