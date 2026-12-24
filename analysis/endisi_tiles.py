"""
ENDISI new built-up along river corridors, tile by tile.

Tiles: 10 x 10 km squares; inside each, the 500 m corridor (each side) of the
cleaned OSM rivers (data/endisi/tiles_corridor.geojson).

Every Earth Engine request covers one tile corridor only (~0.25 M pixels at 20 m),
so nothing hits the 5-minute interactive limit, and no Export task is needed.

Pass 1  per tile: sums and counts of B2, B11/B12 and MNDWI^2 in both periods.
        -> ONE alpha for the group, from the pooled means of both periods:
           alpha = 2*mean(B2) / (mean(B11/B12) + mean(MNDWI^2))
           (identical to computing the means over the whole group corridor at 20 m).
Pass 2  per tile: ENDISI histograms of both periods with that alpha.
        -> ONE Otsu threshold for the group (pooled histogram of both periods),
           or a fixed threshold from the request.
Pass 3  per tile: new built-up = ENDISI_comp > thr, ENDISI_base <= thr,
        dENDISI >= dmin, inside the corridor; area and polygons >= min_area.

Input : data/endisi/request.json
        {"group": "Guder_test", "tiles": ["T...", ...],
         "base": ["2025-10-15", "2025-12-14"], "comp": ["2026-10-15", "2026-12-14"],
         "thr": "otsu" | number, "dmin": 0.15, "min_area_m2": 5000, "mask": "SCL" | "CS+"}
Output: data/endisi/<group>/summary.json, tiles.csv, new_builtup.geojson
"""
import csv, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor

import ee
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "endisi")
SCALE = 20
NBINS, LO, HI = 200, -1.0, 1.0
WORKERS = 8


def init():
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    if sa and key:
        ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj)
    else:
        ee.Initialize(project=prj)


def retry(fn, tries=4):
    for k in range(tries):
        try:
            return fn()
        except Exception as e:  # EE quota / transient errors
            if k == tries - 1:
                raise
            print(f"  retry {k + 1}: {str(e)[:120]}", flush=True)
            time.sleep(5 * 2 ** k)


# ---------------------------------------------------------------- imagery
def s2(region, start, end, mask, cs_min=0.6):
    col = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(region)
           .filterDate(start, ee.Date(end).advance(1, "day"))
           .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 60)))
    if mask == "CS+":
        cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
        col = col.linkCollection(cs, ["cs_cdf"]).map(
            lambda i: i.updateMask(i.select("cs_cdf").gte(cs_min)))
    else:
        def scl(i):
            s = i.select("SCL")
            ok = (s.neq(0).And(s.neq(1)).And(s.neq(3)).And(s.neq(8))
                  .And(s.neq(9)).And(s.neq(10)).And(s.neq(11)))
            return i.updateMask(ok)
        col = col.map(scl)
    col = col.map(lambda i: i.select(["B2", "B3", "B4", "B11", "B12"]).multiply(0.0001))
    return col.median(), col.size()


def parts(img):
    g, s1, s2_ = img.select("B3"), img.select("B11"), img.select("B12")
    mndwi = g.subtract(s1).divide(g.add(s1))
    return img.select("B2"), s1.divide(s2_.max(0.0001)), mndwi.pow(2)


def endisi(img, alpha):
    b, r, m = parts(img)
    corr = r.add(m).multiply(alpha)
    return b.subtract(corr).divide(b.add(corr).max(0.0001)).rename("E")


def images(geom, req):
    bi, bn = s2(geom, *req["base"], req.get("mask", "SCL"))
    ci, cn = s2(geom, *req["comp"], req.get("mask", "SCL"))
    return bi, ci, bn, cn


# ---------------------------------------------------------------- passes
def pass1(tile, req):
    geom = ee.Geometry(tile["geometry"])
    bi, ci, bn, cn = images(geom, req)
    stack = []
    for tag, img in (("0", bi), ("1", ci)):
        b, r, m = parts(img)
        stack += [b.rename("b" + tag), r.rename("r" + tag), m.rename("m" + tag)]
    red = ee.Reducer.sum().unweighted().combine(ee.Reducer.count(), None, True)
    st = ee.Image.cat(stack).reduceRegion(red, geom, SCALE, maxPixels=1e9, tileScale=4)
    return retry(lambda: ee.Dictionary(st).set("n_img0", bn).set("n_img1", cn).getInfo())


def pass2(tile, req, alpha):
    geom = ee.Geometry(tile["geometry"])
    bi, ci, _, _ = images(geom, req)
    h = ee.Reducer.fixedHistogram(LO, HI, NBINS)
    img = ee.Image.cat([endisi(bi, alpha).rename("e0"), endisi(ci, alpha).rename("e1")])
    out = retry(lambda: img.reduceRegion(h, geom, SCALE, maxPixels=1e9, tileScale=4).getInfo())
    tot = np.zeros(NBINS)
    for k in ("e0", "e1"):
        if out.get(k):
            tot += np.array(out[k])[:, 1]
    return tot


def pass3(tile, req, alpha, thr):
    geom = ee.Geometry(tile["geometry"])
    bi, ci, _, _ = images(geom, req)
    eb, ec = endisi(bi, alpha), endisi(ci, alpha)
    d = ec.subtract(eb)
    new = ec.gt(thr).And(eb.lte(thr)).And(d.gte(req.get("dmin", 0.15))).selfMask()
    px = ee.Image.pixelArea()
    areas = ee.Image.cat([px.updateMask(new).rename("new"),
                          px.updateMask(eb.gt(thr)).rename("built0"),
                          px.updateMask(ec.gt(thr)).rename("built1")]) \
        .reduceRegion(ee.Reducer.sum(), geom, SCALE, maxPixels=1e9, tileScale=4)
    minA = req.get("min_area_m2", 5000)
    vec = new.toInt().addBands(d.rename("d")).reduceToVectors(
        geometry=geom, scale=SCALE, geometryType="polygon", eightConnected=True,
        labelProperty="c", reducer=ee.Reducer.mean(), maxPixels=1e9, tileScale=4)
    vec = vec.map(lambda f: f.set({"area_m2": f.geometry().area(1), "dENDISI": f.get("mean")})) \
        .filter(ee.Filter.gte("area_m2", minA)).select(["area_m2", "dENDISI"])
    a = retry(lambda: areas.getInfo())
    v = retry(lambda: vec.getInfo())
    return {"areas": a, "poly": v}


def chips(feats, req, out, n=8, half=750):
    """Sentinel-2 true-colour chips (1.5 x 1.5 km) before / after for the n largest polygons."""
    import math
    d = os.path.join(out, "chips")
    os.makedirs(d, exist_ok=True)
    for old in os.listdir(d):
        os.remove(os.path.join(d, old))
    top = sorted(feats, key=lambda f: -f["properties"]["area_m2"])[:n]
    meta = []
    for i, f in enumerate(top, 1):
        g = ee.Geometry(f["geometry"])
        lon, lat = g.centroid(1).coordinates().getInfo()
        dy, dx = half / 110540, half / (111320 * math.cos(math.radians(lat)))
        box = ee.Geometry.Rectangle([lon - dx, lat - dy, lon + dx, lat + dy])
        for tag, per in (("base", req["base"]), ("comp", req["comp"])):
            img, _ = s2(box, *per, req.get("mask", "SCL"))
            vis = img.visualize(bands=["B4", "B3", "B2"], min=0.0, max=0.3, gamma=1.3)
            outline = ee.Image().byte().paint(ee.FeatureCollection([ee.Feature(g)]), 1, 2) \
                .visualize(palette=["ffff00"])
            png = retry(lambda: ee.data.computePixels({
                "expression": vis.blend(outline), "fileFormat": "PNG",
                "grid": {"dimensions": {"width": 300, "height": 300},
                         "affineTransform": {"scaleX": 2 * dx / 300, "shearX": 0, "translateX": lon - dx,
                                             "shearY": 0, "scaleY": -2 * dy / 300, "translateY": lat + dy},
                         "crsCode": "EPSG:4326"}}))
            open(os.path.join(d, f"{i:02d}_{tag}.png"), "wb").write(png)
        meta.append({"rank": i, "lon": round(lon, 5), "lat": round(lat, 5),
                     "area_ha": f["properties"]["area_ha"], "tile_id": f["properties"]["tile_id"],
                     "dENDISI": round(f["properties"]["dENDISI"] or 0, 3)})
    json.dump(meta, open(os.path.join(d, "chips.json"), "w"), indent=1)
    print(f"chips: {len(meta)}", flush=True)


def otsu(counts):
    centres = LO + (np.arange(NBINS) + 0.5) * (HI - LO) / NBINS
    w = counts / counts.sum()
    best, thr = -1, None
    for i in range(1, NBINS):
        w0, w1 = w[:i].sum(), w[i:].sum()
        if w0 == 0 or w1 == 0:
            continue
        m0 = (w[:i] * centres[:i]).sum() / w0
        m1 = (w[i:] * centres[i:]).sum() / w1
        v = w0 * w1 * (m0 - m1) ** 2
        if v > best:
            best, thr = v, LO + i * (HI - LO) / NBINS   # edge between bins i-1 and i
    return float(thr)


def run_all(fn, tiles, *a):
    res = [None] * len(tiles)
    t0 = time.time()

    def job(k):
        try:
            res[k] = fn(tiles[k], *a)
        except Exception as e:
            res[k] = e
        return k
    with ThreadPoolExecutor(WORKERS) as ex:
        for n, k in enumerate(ex.map(job, range(len(tiles))), 1):
            if n % 10 == 0 or n == len(tiles):
                print(f"  {fn.__name__}: {n}/{len(tiles)} tiles, {time.time() - t0:.0f} s", flush=True)
    return res


# ---------------------------------------------------------------- main
def main():
    req = json.load(open(os.environ.get("REQUEST") or os.path.join(DATA, "request.json")))
    group = req["group"]
    # corridor file: the first network by default; "tiles_corridor_v2.geojson" for the v2 additions
    allt = json.load(open(os.path.join(DATA, os.path.basename(req.get("corridor") or "tiles_corridor.geojson"))))["features"]
    want = set(req["tiles"])
    tiles = [dict(f, id=f["properties"]["tile_id"]) for f in allt if f["properties"]["tile_id"] in want]
    print(f"group {group}: {len(tiles)} tiles", flush=True)
    out = os.path.join(DATA, group)
    os.makedirs(out, exist_ok=True)
    init()
    T0 = time.time()

    # pass 1 -> alpha
    p1 = run_all(pass1, tiles, req)
    bad = [str(x)[:200] for x in p1 if isinstance(x, Exception)]
    print(f"pass1 errors: {len(bad)}", bad[:3], flush=True)
    S = {k: 0.0 for k in ("b", "r", "m", "nb", "nr", "nm")}
    for x in p1:
        if isinstance(x, Exception):
            continue
        for t in "01":
            for k in "brm":
                S[k] += x.get(f"{k}{t}_sum") or 0
                S["n" + k] += x.get(f"{k}{t}_count") or 0
    if S["nb"] < 100:
        sys.exit("too few clear pixels for alpha")
    alpha = 2 * (S["b"] / S["nb"]) / max(S["r"] / S["nr"] + S["m"] / S["nm"], 1e-4)
    print(f"alpha = {alpha:.4f} from {int(S['nb'])} pixel-observations", flush=True)

    # pass 2 -> threshold
    p2 = run_all(pass2, tiles, req, alpha)
    print(f"pass2 errors: {sum(isinstance(x, Exception) for x in p2)}", flush=True)
    hist = sum(x for x in p2 if not isinstance(x, Exception))
    thr_otsu = otsu(hist)
    thr = thr_otsu if req.get("thr", "otsu") == "otsu" else float(req["thr"])
    print(f"Otsu = {thr_otsu:.3f}; threshold used = {thr:.3f}", flush=True)

    # pass 3 -> areas and polygons
    p3 = run_all(pass3, tiles, req, alpha, thr)
    rows, feats, errors = [], [], []
    for t, a, b in zip(tiles, p1, p3):
        pr = t["properties"]
        if isinstance(a, Exception) or isinstance(b, Exception):
            errors.append({"tile": t["id"], "error": str(a if isinstance(a, Exception) else b)[:300]})
            continue
        ar = b["areas"]
        rows.append({"tile_id": t["id"], "network": pr.get("network"), "rivers": pr.get("rivers"),
                     "corr_km2": pr.get("corr_km2"), "lon": pr.get("lon"), "lat": pr.get("lat"),
                     "img_base": a.get("n_img0"), "img_comp": a.get("n_img1"),
                     "built_base_ha": round((ar.get("built0") or 0) / 1e4, 2),
                     "built_comp_ha": round((ar.get("built1") or 0) / 1e4, 2),
                     "new_ha": round((ar.get("new") or 0) / 1e4, 2),
                     "n_polygons": len(b["poly"].get("features", []))})
        for f in b["poly"].get("features", []):
            f["properties"].update(tile_id=t["id"], area_ha=round(f["properties"]["area_m2"] / 1e4, 3))
            feats.append(f)

    with open(os.path.join(out, "tiles.csv"), "w", newline="") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    json.dump({"type": "FeatureCollection", "features": feats},
              open(os.path.join(out, "new_builtup.geojson"), "w"))
    if req.get("chips", 0) and feats:
        chips(feats, req, out, n=int(req["chips"]))
    centres = (LO + (np.arange(NBINS) + 0.5) * (HI - LO) / NBINS).round(3).tolist()
    summary = {"group": group, "tiles": len(tiles), "tiles_ok": len(rows), "errors": errors,
               "alpha": alpha, "otsu": thr_otsu, "thr_used": thr, "thr_mode": str(req.get("thr", "otsu")),
               "base": req["base"], "comp": req["comp"], "dmin": req.get("dmin", 0.15),
               "mask": req.get("mask", "SCL"), "min_area_m2": req.get("min_area_m2", 5000),
               "pixel_obs": int(S["nb"]),
               "corridor_km2": round(sum(r["corr_km2"] or 0 for r in rows), 1),
               "built_base_ha": round(sum(r["built_base_ha"] for r in rows), 1),
               "built_comp_ha": round(sum(r["built_comp_ha"] for r in rows), 1),
               "new_ha": round(sum(r["new_ha"] for r in rows), 1),
               "polygons": len(feats), "minutes": round((time.time() - T0) / 60, 1),
               "hist_centres": centres, "hist_counts": hist.astype(int).tolist()}
    json.dump(summary, open(os.path.join(out, "summary.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in summary.items() if not k.startswith("hist")}, indent=1), flush=True)


if __name__ == "__main__":
    main()
