"""
Dam-site screening along the selected rivers — Earth Engine part.

Stage A (all candidate points, data/dam_sites/candidates.csv):
  - bed elevation: minimum of Copernicus GLO-30 DEM within 150 m of the point
  - valley cross-section: DEM pixels along an 8 km transect perpendicular to the river,
    returned as (signed distance m, elevation m) lists
  - flow: the HydroSHEDS Free-Flowing Rivers reach with the largest drainage area within
    1.5 km: DIS_AV_CMS (mean discharge, m3/s) and UPLAND_SKM (km2)
Stage B (shortlist, data/dam_sites/shortlist.csv with columns cid, crest, bed):
  - reservoir at crest elevation: cells between bed and crest elevation that are reachable from a seed
    400 m upstream without crossing the dam line (cumulativeCost flood fill), within 50 km;
    returns area (km2) and volume (million m3)

Output: data/dam_sites/stageA.json or stageB.json (list of dicts), written in chunks so a
partial run still keeps what was done.
"""
import argparse, csv, json, math, os, sys, time
import ee

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data", "dam_sites")


def init():
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    if sa and key:
        ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj)
    else:
        ee.Initialize(project=prj)


def dem():
    return ee.ImageCollection("COPERNICUS/DEM/GLO30").select("DEM").mosaic() \
        .setDefaultProjection(ee.Projection("EPSG:4326").atScale(30))


def read_csv(name):
    with open(os.path.join(D, name), newline="") as f:
        return list(csv.DictReader(f))


def call(obj, tries=3):
    for i in range(tries):
        try:
            return obj.getInfo()
        except ee.EEException as e:
            print("  retry", i + 1, str(e)[:150], flush=True)
            if "timed out" not in str(e).lower() and "too many" not in str(e).lower() and i:
                raise
            time.sleep(10 * (i + 1))
    raise RuntimeError("giving up on chunk")


def stage_a(rows, chunk):
    z = dem()
    ffr = ee.FeatureCollection("WWF/HydroSHEDS/v1/FreeFlowingRivers")
    lonlat = ee.Image.pixelLonLat()
    out = []
    for s in range(0, len(rows), chunk):
        part = rows[s:s + chunk]
        feats = []
        for r in part:
            lon0, lat0 = float(r["lon"]), float(r["lat"])
            kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
            dx = (float(r["t1_lon"]) - float(r["t2_lon"])) * kx
            dy = (float(r["t1_lat"]) - float(r["t2_lat"])) * ky
            n = math.hypot(dx, dy)
            feats.append(ee.Feature(ee.Geometry.Point([lon0, lat0]), {
                "cid": int(r["cid"]), "lon0": lon0, "lat0": lat0, "ax": kx * dx / n, "ay": ky * dy / n,
                "t": [float(r["t1_lon"]), float(r["t1_lat"]), float(r["t2_lon"]), float(r["t2_lat"])]}))
        fc = ee.FeatureCollection(feats)

        def per(f):
            p = f.geometry()
            t = ee.List(f.get("t"))
            line = ee.Geometry.LineString([[t.get(0), t.get(1)], [t.get(2), t.get(3)]])
            bed = z.reduceRegion(ee.Reducer.min(), p.buffer(150), 30).get("DEM")
            sdist = lonlat.select("longitude").subtract(ee.Number(f.get("lon0"))).multiply(ee.Number(f.get("ax"))) \
                .add(lonlat.select("latitude").subtract(ee.Number(f.get("lat0"))).multiply(ee.Number(f.get("ay")))) \
                .rename("s")
            prof = sdist.addBands(z.rename("z")).reduceRegion(ee.Reducer.toList().repeat(2), line, 30)
            reach = ffr.filterBounds(p.buffer(1500)).sort("UPLAND_SKM", False).first()
            has = ffr.filterBounds(p.buffer(1500)).size().gt(0)
            return ee.Feature(None, {
                "cid": f.get("cid"), "bed": bed,
                "s": ee.List(prof.get("list")).get(0), "z": ee.List(prof.get("list")).get(1),
                "q": ee.Algorithms.If(has, ee.Feature(reach).get("DIS_AV_CMS"), None),
                "up": ee.Algorithms.If(has, ee.Feature(reach).get("UPLAND_SKM"), None)})

        res = call(fc.map(per))
        for f in res["features"]:
            p = f["properties"]
            o = {k: p.get(k) for k in ("cid", "bed", "q", "up")}
            o["s"] = [round(v) for v in (p.get("s") or [])]
            o["z"] = [round(v, 1) for v in (p.get("z") or [])]
            out.append(o)
        print(f"stage A {min(s + chunk, len(rows))}/{len(rows)}", flush=True)
        if (s // chunk) % 10 == 0:
            save("stageA.json", out)
    save("stageA.json", out)


def stage_b(rows, cands, chunk, scale):
    z = dem()
    byid = {r["cid"]: r for r in cands}
    out = []
    for s in range(0, len(rows), chunk):
        part = rows[s:s + chunk]
        feats = []
        for r in part:
            c = byid[r["cid"]]
            feats.append(ee.Feature(ee.Geometry.Point([float(c["lon"]), float(c["lat"])]), {
                "cid": int(r["cid"]), "crest": float(r["crest"]), "bed": float(r["bed"]),
                "seed": [float(c["seed_lon"]), float(c["seed_lat"])],
                "t": [float(c["t1_lon"]), float(c["t1_lat"]), float(c["t2_lon"]), float(c["t2_lat"])]}))
        fc = ee.FeatureCollection(feats)

        def per(f):
            p = f.geometry()
            crest = ee.Number(f.get("crest"))
            t = ee.List(f.get("t"))
            line = ee.Geometry.LineString([[t.get(0), t.get(1)], [t.get(2), t.get(3)]])
            region = p.buffer(50000)
            barrier = ee.Image(0).paint(ee.FeatureCollection([ee.Feature(line)]), 1, 3)
            # flood only cells between the river bed and the crest: cells below the bed are the
            # downstream valley or other valleys, through which the fill would leak around the dam
            cost = ee.Image(1).updateMask(z.lt(crest)).updateMask(z.gte(ee.Number(f.get("bed")).subtract(2))) \
                .updateMask(barrier.Not()).clip(region)
            seed = ee.Image(0).paint(ee.FeatureCollection([ee.Feature(ee.Geometry.Point(f.get("seed")).buffer(120))]), 1)
            reach = cost.cumulativeCost(source=seed, maxDistance=60000).mask()
            depth = ee.Image.constant(crest).subtract(z).max(0)
            st = ee.Image.pixelArea().rename("a").addBands(depth.multiply(ee.Image.pixelArea()).rename("v")) \
                .updateMask(reach).reduceRegion(ee.Reducer.sum(), region, scale, maxPixels=1e9, tileScale=4)
            return ee.Feature(None, {"cid": f.get("cid"), "area_km2": ee.Number(st.get("a")).divide(1e6),
                                     "vol_mcm": ee.Number(st.get("v")).divide(1e6)})

        res = call(fc.map(per))
        out += [f["properties"] for f in res["features"]]
        print(f"stage B {min(s + chunk, len(rows))}/{len(rows)}", flush=True)
        save("stageB.json", out)
    save("stageB.json", out)


def save(name, obj):
    with open(os.path.join(D, name), "w") as f:
        json.dump(obj, f)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["A", "B"], required=True)
    ap.add_argument("--chunk", type=int, default=100)
    ap.add_argument("--scale", type=int, default=120)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    init()
    cands = read_csv("candidates.csv")
    if a.stage == "A":
        stage_a(cands[:a.limit] if a.limit else cands, a.chunk)
    else:
        sl = read_csv("shortlist.csv")
        stage_b(sl[:a.limit] if a.limit else sl, cands, a.chunk, a.scale)
