"""
New-water detector for Ethiopia (Aqua Monitor idea, on Dynamic World).

For each 0.25-degree tile (data/water/tiles.json):
  now   = share of Dynamic World scenes labelled water in the last `months` months
  prev  = the same share in the same months one year earlier
  known = any water ever seen 1984-2021 (JRC Global Surface Water max_extent), grown by 60 m
  new water = now >= 0.6, at least 3 clear scenes, outside `known`
Polygons of `min_ha` or more are kept, with: area, now, prev, scenes, and whether they
lie within 300 m of known water (growth of an existing water body) or not (isolated).

  python analysis/new_water.py shard I N      -> data/water/parts/shard_I.json
  python analysis/new_water.py merge          -> data/water/<run>/new_water.geojson, summary.json; index.json
Request: data/water/request.json  {"end": "YYYY-MM-DD" or "", "months": 3, "min_ha": 2}
"""
import datetime as dt, json, math, os, sys, time, glob
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "water")
SCALE, WORKERS = 30, 8


def request():
    p = os.path.join(DATA, "request.json")
    r = json.load(open(p)) if os.path.exists(p) else {}
    end = dt.date.fromisoformat(r["end"]) if r.get("end") else dt.date.today()
    months = int(r.get("months", 3))
    y, m = end.year, end.month - months
    while m <= 0:
        m += 12; y -= 1
    start = dt.date(y, m, min(end.day, 28))
    return dict(end=end.isoformat(), start=start.isoformat(),
                pend=end.replace(year=end.year - 1).isoformat(), pstart=start.replace(year=start.year - 1).isoformat(),
                months=months, min_ha=float(r.get("min_ha", 2)), run=r.get("run") or end.strftime("%Y-%m-%d"))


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
            print(f"  retry {k + 1}: {str(e)[:140]}", flush=True)
            time.sleep(5 * 2 ** k)


def tile_job(ee, t, R):
    region = ee.Geometry(t["geom"])
    dw = ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterBounds(region).select("label")
    def share(a, b):
        c = dw.filterDate(a, ee.Date(b).advance(1, "day"))
        return c.map(lambda i: i.eq(0)).mean().unmask(0), c.count().unmask(0)
    now, n_now = share(R["start"], R["end"])
    prev, n_prev = share(R["pstart"], R["pend"])
    jrc = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select("max_extent").unmask(0)
    known = jrc.focalMax(60, "circle", "meters")
    near = jrc.focalMax(300, "circle", "meters")
    new = now.gte(0.6).And(n_now.gte(3)).And(known.Not())
    vec = new.selfMask().rename("w").reduceToVectors(geometry=region, scale=SCALE, geometryType="polygon",
                                                     eightConnected=True, maxPixels=1e9, labelProperty="w")
    vec = vec.map(lambda f: f.set("area_ha", f.geometry().area(10).divide(1e4)))
    vec = vec.filter(ee.Filter.gte("area_ha", R["min_ha"]))
    stack = ee.Image.cat([now.rename("now"), prev.rename("prev"), n_now.rename("n_now"), n_prev.rename("n_prev"), near.rename("near")])
    vec = stack.reduceRegions(collection=vec, reducer=ee.Reducer.mean(), scale=SCALE, tileScale=4)
    vec = vec.map(lambda f: ee.Feature(f.geometry().simplify(30), f.toDictionary(["area_ha", "now", "prev", "n_now", "n_prev", "near"])))
    fc = retry(lambda: vec.limit(400).getInfo())
    out = []
    for f in fc.get("features", []):
        p = f["properties"]
        p["tile"] = t["id"]
        out.append({"type": "Feature", "geometry": f["geometry"], "properties": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in p.items()}})
    return out


def shard(i, n):
    ee = init()
    R = request()
    tiles = json.load(open(os.path.join(DATA, "tiles.json")))["tiles"]
    mine = tiles[i::n]
    print(f"shard {i}/{n}: {len(mine)} tiles, now {R['start']}..{R['end']}, prev {R['pstart']}..{R['pend']}", flush=True)
    feats, errors, t0 = [], [], time.time()
    def one(t):
        try:
            return t["id"], tile_job(ee, t, R), None
        except Exception as e:
            return t["id"], [], str(e)[:200]
    with ThreadPoolExecutor(WORKERS) as ex:
        for k, (tid, fs, err) in enumerate(ex.map(one, mine), 1):
            feats += fs
            if err:
                errors.append([tid, err]); print("  ERR", tid, err, flush=True)
            if k % 25 == 0:
                print(f"  {k}/{len(mine)} tiles, {len(feats)} polygons, {time.time() - t0:.0f} s", flush=True)
    os.makedirs(os.path.join(DATA, "parts"), exist_ok=True)
    json.dump({"request": R, "shard": i, "of": n, "features": feats, "errors": errors},
              open(os.path.join(DATA, "parts", f"shard_{i}.json"), "w"))
    print(f"shard {i} done: {len(feats)} polygons, {len(errors)} tile errors, {time.time() - t0:.0f} s")


def km(a, b, c, d):
    r = math.pi / 180; x = math.sin((c - a) * r / 2); y = math.sin((d - b) * r / 2)
    return 12742 * math.asin(math.sqrt(x * x + math.cos(a * r) * math.cos(c * r) * y * y))


def centroid(g):
    ring = g["coordinates"][0] if g["type"] == "Polygon" else max((p[0] for p in g["coordinates"]), key=len)
    xs, ys = [c[0] for c in ring], [c[1] for c in ring]
    return sum(ys) / len(ys), sum(xs) / len(xs)


def merge():
    parts = sorted(glob.glob(os.path.join(DATA, "parts", "shard_*.json")))
    P = [json.load(open(p)) for p in parts]
    R = P[0]["request"]
    feats = [f for p in P for f in p["features"]]
    errors = [e for p in P for e in p["errors"]]
    dams = []
    for fn, kind in [("existing.json", "existing"), ("proposed.json", "proposed")]:
        p = os.path.join(ROOT, "data", "dams", fn)
        if os.path.exists(p):
            dams += [dict(d, kind=kind) for d in json.load(open(p))["dams"] if d.get("lat") is not None]
    out = []
    for k, f in enumerate(sorted(feats, key=lambda f: -f["properties"]["area_ha"]), 1):
        p = f["properties"]
        lat, lon = centroid(f["geometry"])
        best = min(((km(lat, lon, d["lat"], d["lon"]), d) for d in dams), key=lambda x: x[0], default=(None, None))
        dd, d = best
        p.update(id=f"w{k:04d}", lat=round(lat, 5), lon=round(lon, 5))
        if d is not None:
            p.update(dam=d["name"], dam_kind=d["kind"], dam_km=round(dd, 1))
        if d is not None and dd <= 10:
            cls = "known dam" if d["kind"] == "existing" else "proposed dam site"
        elif p.get("near", 0) > 0.5:
            cls = "growth of known water"
        else:
            cls = "isolated new water"
        p["class"] = cls
        p["appeared"] = p.get("prev", 0) < 0.3 and p.get("n_prev", 0) >= 3   # not water a year ago
        out.append(f)
    run = R["run"]
    os.makedirs(os.path.join(DATA, run), exist_ok=True)
    json.dump({"type": "FeatureCollection", "features": out}, open(os.path.join(DATA, run, "new_water.geojson"), "w"), separators=(",", ":"))
    by = {}
    for f in out:
        c = f["properties"]["class"]; by.setdefault(c, [0, 0.0]); by[c][0] += 1; by[c][1] += f["properties"]["area_ha"]
    summ = dict(run=run, request=R, polygons=len(out), tile_errors=len(errors), errors=errors[:50],
                by_class={c: {"n": v[0], "ha": round(v[1], 1)} for c, v in by.items()},
                appeared=sum(f["properties"]["appeared"] for f in out), generated=dt.datetime.utcnow().isoformat(timespec="minutes") + "Z")
    json.dump(summ, open(os.path.join(DATA, run, "summary.json"), "w"), indent=1)
    idx_p = os.path.join(DATA, "index.json")
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else {"runs": []}
    idx["runs"] = [r for r in idx["runs"] if r["run"] != run] + [dict(run=run, start=R["start"], end=R["end"], polygons=len(out), generated=summ["generated"])]
    idx["runs"].sort(key=lambda r: r["run"], reverse=True)
    json.dump(idx, open(idx_p, "w"), indent=1)
    print(json.dumps(summ, indent=1)[:2000])


if __name__ == "__main__":
    if sys.argv[1] == "shard":
        shard(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1] == "merge":
        merge()
