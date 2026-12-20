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
    hyb = ee.FeatureCollection("WWF/HydroSHEDS/v1/Basins/hybas_5")
    nile_id = ee.Number(hyb.filterBounds(ee.Geometry.Point(35.0936, 11.2157)).first().get("MAIN_BAS"))
    stack = ee.Image.cat([now.rename("now"), prev.rename("prev"), n_now.rename("n_now"), n_prev.rename("n_prev"), near.rename("near")])
    vec = stack.reduceRegions(collection=vec, reducer=ee.Reducer.mean(), scale=SCALE, tileScale=4)
    def tag(f):
        b = hyb.filterBounds(f.geometry().centroid(30)).first()
        mb = ee.Algorithms.If(b, ee.Feature(b).get("MAIN_BAS"), -1)
        return ee.Feature(f.geometry().simplify(30), f.toDictionary(["area_ha", "now", "prev", "n_now", "n_prev", "near"])).set("nile", ee.Number(mb).eq(nile_id))
    vec = vec.map(tag)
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
    from shapely.geometry import shape, mapping, Point
    from shapely.ops import unary_union
    parts = sorted(glob.glob(os.path.join(DATA, "parts", "shard_*.json")))
    P = [json.load(open(p)) for p in parts]
    R = P[0]["request"]
    raw = [f for p in P for f in p["features"]]
    errors = [e for p in P for e in p["errors"]]
    # polygons cut by tile edges: join those that touch (a 1e-5 degree buffer closes the seams)
    geoms = [shape(f["geometry"]).buffer(1e-5) for f in raw]
    groups = unary_union(geoms)
    groups = list(groups.geoms) if groups.geom_type == "MultiPolygon" else [groups]
    from shapely.strtree import STRtree
    tree = STRtree(geoms)
    dams = []
    for fn, kind in [("existing.json", "existing"), ("proposed.json", "proposed")]:
        p = os.path.join(ROOT, "data", "dams", fn)
        if os.path.exists(p):
            dams += [dict(d, kind=kind) for d in json.load(open(p))["dams"] if d.get("lat") is not None]
    out = []
    for g in groups:
        idx = [int(i) for i in tree.query(g, predicate="intersects")]
        mem = [raw[i]["properties"] for i in idx]
        A = sum(m["area_ha"] for m in mem)
        wavg = lambda k: sum(m.get(k, 0) * m["area_ha"] for m in mem) / A
        lat, lon = g.representative_point().y, g.centroid.x
        c = math.cos(math.radians(g.centroid.y))
        def dist_km(d):   # point to polygon, local flat-earth scaling
            return g.distance(Point(d["lon"], d["lat"])) * 111.32 * (c if True else 1)
        best = min(((dist_km(d), d) for d in dams), key=lambda x: x[0], default=(None, None))
        p = dict(area_ha=round(A, 2), now=round(wavg("now"), 3), prev=round(wavg("prev"), 3), n_now=round(wavg("n_now"), 1),
                 n_prev=round(wavg("n_prev"), 1), near=round(wavg("near"), 3), nile=any(m.get("nile") for m in mem),
                 tiles=sorted({m["tile"] for m in mem}), lat=round(lat, 5), lon=round(g.representative_point().x, 5))
        dd, d = best
        if d is not None:
            p.update(dam=d["name"], dam_kind=d["kind"], dam_km=round(dd, 2))
        if d is not None and dd <= 2:
            p["class"] = "reservoir of a listed dam" if d["kind"] == "existing" else "at a proposed dam site"
        elif p["near"] > 0.5:
            p["class"] = "growth of known water"
        else:
            p["class"] = "isolated new water"
        p["appeared"] = p["prev"] < 0.3 and p["n_prev"] >= 3       # not water a year ago
        p["alert"] = p["class"] in ("isolated new water", "at a proposed dam site") and p["appeared"] and p["nile"]
        geom = g.buffer(-1e-5).simplify(0.0002)
        out.append({"type": "Feature", "geometry": mapping(geom if not geom.is_empty else g), "properties": p})
    # pieces of a listed dam's reservoir that clouds or narrow arms cut off: within 1 km of it, same reservoir
    from shapely.geometry import shape as _shape
    for _ in range(3):
        res = [(_shape(f["geometry"]), f["properties"]) for f in out if f["properties"]["class"] == "reservoir of a listed dam"]
        if not res:
            break
        rt = STRtree([g for g, _p in res])
        changed = 0
        for f in out:
            q = f["properties"]
            if q["class"] not in ("isolated new water", "growth of known water"):
                continue
            g = _shape(f["geometry"])
            for i in rt.query(g.buffer(0.009)):
                rg, rp = res[int(i)]
                if g.distance(rg) * 111.32 * math.cos(math.radians(q["lat"])) <= 1:
                    q.update(**{"class": "reservoir of a listed dam", "dam": rp["dam"], "dam_kind": "existing", "dam_km": rp["dam_km"], "alert": False})
                    changed += 1
                    break
        if not changed:
            break
    out.sort(key=lambda f: (not f["properties"]["alert"], -f["properties"]["area_ha"]))
    for k, f in enumerate(out, 1):
        f["properties"]["id"] = f"w{k:04d}"
        gj = f["geometry"]
        def rnd(cs): return [round(cs[0], 5), round(cs[1], 5)] if isinstance(cs[0], float) else [rnd(x) for x in cs]
        gj["coordinates"] = rnd(gj["coordinates"])
    run = R["run"]
    os.makedirs(os.path.join(DATA, run), exist_ok=True)
    json.dump({"type": "FeatureCollection", "request": R, "features": out}, open(os.path.join(DATA, run, "new_water.geojson"), "w"), separators=(",", ":"))
    # light copy for the dashboard: Nile basin only, coordinates to 4 decimals (about 10 m)
    def r4(cs): return [round(cs[0], 4), round(cs[1], 4)] if isinstance(cs[0], float) else [r4(x) for x in cs]
    light = [{"type": "Feature", "properties": f["properties"], "geometry": {"type": f["geometry"]["type"], "coordinates": r4(f["geometry"]["coordinates"])}}
             for f in out if f["properties"]["nile"]]
    json.dump({"type": "FeatureCollection", "request": R, "features": light}, open(os.path.join(DATA, run, "new_water_nile.geojson"), "w"), separators=(",", ":"))
    by = {}
    for f in out:
        q = f["properties"]; key = q["class"] + (" (Nile basin)" if q["nile"] else " (outside the Nile basin)")
        by.setdefault(key, [0, 0.0]); by[key][0] += 1; by[key][1] += q["area_ha"]
    summ = dict(run=run, request=R, polygons=len(out), raw_polygons=len(raw), tile_errors=len(errors), errors=errors[:50],
                by_class={c: {"n": v[0], "ha": round(v[1], 1)} for c, v in sorted(by.items())},
                alerts=sum(f["properties"]["alert"] for f in out),
                generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"))
    json.dump(summ, open(os.path.join(DATA, run, "summary.json"), "w"), indent=1)
    idx_p = os.path.join(DATA, "index.json")
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else {"runs": []}
    idx["runs"] = [r for r in idx["runs"] if r["run"] != run] + [dict(run=run, start=R["start"], end=R["end"], polygons=len(out), alerts=summ["alerts"], generated=summ["generated"])]
    idx["runs"].sort(key=lambda r: r["run"], reverse=True)
    json.dump(idx, open(idx_p, "w"), indent=1)
    print(json.dumps(summ, indent=1)[:2500])


if __name__ == "__main__":
    if sys.argv[1] == "shard":
        shard(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1] == "merge":
        merge()
