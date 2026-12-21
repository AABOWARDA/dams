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
  python analysis/new_water.py reclass RUN     -> classify an existing run again with the rules below (no Earth Engine)
Request: data/water/request.json  {"end": "YYYY-MM-DD" or "", "months": 3, "min_ha": 2}
         or with explicit dates and a label: {"start": "2026-02-01", "end": "2026-04-30", "season": "dry", "run": "2026-dry"}

Classes (merge / reclass):
  reservoir of a listed dam   within 2 km of an existing or under-construction dam in the ministry list
  at a proposed dam site      within 2 km of a proposed dam
  growth of known water       mostly within 300 m of water mapped 1984-2021
  probably river channel      on a monitored river, widest point < 100 m and no widening (widest point
                              <= 2.5 x its mean width): narrow channels the 30 m JRC map missed
  appeared this year          not water in the same months a year earlier
  new since 2021, full for over a year   water a year earlier too, compact shape: reservoirs built 2022-2025
  other new water             the rest (small, patchy or seasonal)
MNDWI check: share of clear Sentinel-2 scenes (Cloud Score+ >= 0.6) with MNDWI > 0 over the polygon;
  for bodies of 5 ha or more, >= 0.5 confirms Dynamic World ("mndwi_ok"), lower means "check by eye";
  under 5 ha no verdict (the 20 m SWIR band mixes water and shore).
Alert (Nile basin): appeared this year, new since 2021 full for over a year, or at a proposed dam site
  (the last only if it appeared this year or is compact and full for over a year).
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
    if r.get("start"):
        start = dt.date.fromisoformat(r["start"])
    else:
        y, m = end.year, end.month - months
        while m <= 0:
            m += 12; y -= 1
        start = dt.date(y, m, min(end.day, 28))
    season = r.get("season") or ("dry" if end.month in (2, 3, 4, 5) else "wet" if end.month in (9, 10, 11, 12) else "")
    return dict(end=end.isoformat(), start=start.isoformat(),
                pend=end.replace(year=end.year - 1).isoformat(), pstart=start.replace(year=start.year - 1).isoformat(),
                months=months, min_ha=float(r.get("min_ha", 2)), season=season, run=r.get("run") or end.strftime("%Y-%m-%d"))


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
    # MNDWI check on the same window: share of clear Sentinel-2 scenes (Cloud Score+) with MNDWI > 0
    s2 = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(region)
          .filterDate(R["start"], ee.Date(R["end"]).advance(1, "day"))
          .linkCollection(ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"), ["cs_cdf"]))
    mndwi = s2.map(lambda i: i.normalizedDifference(["B3", "B11"]).gt(0).updateMask(i.select("cs_cdf").gte(0.6)).rename("m")).mean().unmask(0)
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
    stack = ee.Image.cat([now.rename("now"), prev.rename("prev"), n_now.rename("n_now"), n_prev.rename("n_prev"), near.rename("near"), mndwi.rename("mndwi")])
    vec = stack.reduceRegions(collection=vec, reducer=ee.Reducer.mean(), scale=SCALE, tileScale=4)
    def tag(f):
        b = hyb.filterBounds(f.geometry().centroid(30)).first()
        mb = ee.Algorithms.If(b, ee.Feature(b).get("MAIN_BAS"), -1)
        return ee.Feature(f.geometry().simplify(30), f.toDictionary(["area_ha", "now", "prev", "n_now", "n_prev", "near", "mndwi"])).set("nile", ee.Number(mb).eq(nile_id))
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
                 **({"mndwi": round(wavg("mndwi"), 3)} if all("mndwi" in m for m in mem) else {}),
                 tiles=sorted({m["tile"] for m in mem}), lat=round(lat, 5), lon=round(g.representative_point().x, 5))
        dd, d = best
        if d is not None:
            p.update(dam=d["name"], dam_kind=d["kind"], dam_km=round(dd, 2))
        if d is not None and dd <= 2:
            p["class"] = "reservoir of a listed dam" if d["kind"] == "existing" else "at a proposed dam site"
        elif p["near"] > 0.5:
            p["class"] = "growth of known water"
        else:
            p["class"] = "isolated new water"     # split by classify() below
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
    for f in out:
        f["properties"]["run_name"] = R["run"]
    classify(out)
    for f in out:
        f["properties"].pop("run_name", None)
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
    write_index(R, run, out, summ)
    print(json.dumps(summ, indent=1)[:2500])


def write_index(R, run, out, summ):
    idx_p = os.path.join(DATA, "index.json")
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else {"runs": []}
    idx["runs"] = [r for r in idx["runs"] if r["run"] != run] + [dict(run=run, start=R["start"], end=R["end"], season=R.get("season", ""),
                                                                      polygons=len(out), alerts=summ["alerts"], generated=summ["generated"])]
    idx["runs"].sort(key=lambda r: r["end"], reverse=True)
    json.dump(idx, open(idx_p, "w"), indent=1)


APPEARED, SINCE2021, CHANNEL, OTHER = "appeared this year", "new since 2021, full for over a year", "probably river channel", "other new water"


def shape_measures(geom, lat):
    """widest point (m), mean width (m), long/thin flag, in a local metric frame."""
    import numpy as np, shapely
    from shapely.geometry import shape
    k = math.cos(math.radians(lat))
    g = shapely.transform(shape(geom), lambda c: c * np.array([111320 * k, 110574])).buffer(0)
    big = max(getattr(g, "geoms", [g]), key=lambda q: q.area)
    widest = 2 * shapely.maximum_inscribed_circle(big, tolerance=5).length
    mean_w = g.area / max(g.length / 2, 1)
    mrr = g.minimum_rotated_rectangle
    xs, ys = mrr.exterior.coords.xy
    sides = sorted(np.hypot(np.diff(xs), np.diff(ys))[:4])
    elong, fill = sides[-1] / max(sides[0], 1e-9), g.area / max(mrr.area, 1e-9)
    return round(widest), round(mean_w), bool(elong > 5 or fill < 0.25)


def rivers_tree():
    from shapely.geometry import shape
    from shapely.strtree import STRtree
    p = os.path.join(ROOT, "data", "endisi", "map", "rivers.geojson")
    if not os.path.exists(p):
        return None, []
    rl = [shape(f["geometry"]) for f in json.load(open(p))["features"]]
    return STRtree(rl), rl


def classify(out, other_runs=True):
    """Split isolated new water into channel / appeared / since-2021 / other, add shape, MNDWI check, alerts,
    and note which other scans saw water at the same place."""
    from shapely.geometry import shape
    tree, rl = rivers_tree()
    for f in out:
        q = f["properties"]
        g = shape(f["geometry"])
        on_river = bool(tree is not None and any(g.distance(rl[int(i)]) < 0.001 for i in tree.query(g.buffer(0.001))))
        widest, mean_w, thin = shape_measures(f["geometry"], q["lat"])
        q.update(on_river=on_river, widest_m=widest, mean_width_m=mean_w, thin=thin)
        q["appeared"] = q["prev"] < 0.3 and q["n_prev"] >= 3          # not water in the same months a year earlier
        # narrow, even width, along a mapped river, and water there a year ago too (a channel that was dry last year stays an alert)
        channel = on_river and widest < 100 and widest <= 2.5 * mean_w and not q["appeared"]
        if q["class"] in ("isolated new water", APPEARED, SINCE2021, CHANNEL, OTHER):
            q["class"] = (CHANNEL if channel else APPEARED if q["appeared"]
                          else SINCE2021 if (q["prev"] >= 0.6 and not thin) else OTHER)
        if "mndwi" in q:   # MNDWI uses the 20 m SWIR band: on bodies under 5 ha edge pixels dominate, so no verdict there
            q["mndwi_ok"] = (q["mndwi"] >= 0.5) if q["area_ha"] >= 5 else None
        prop_ok = q["class"] == "at a proposed dam site" and (q["appeared"] or (q["prev"] >= 0.6 and not thin))
        q["alert"] = bool(q["nile"] and (q["class"] in (APPEARED, SINCE2021) or prop_ok))
    if other_runs:
        mark_other_runs(out)


def mark_other_runs(out):
    """also_in: other scans (by run name) with a water polygon overlapping this one."""
    from shapely.geometry import shape
    from shapely.strtree import STRtree
    idx_p = os.path.join(DATA, "index.json")
    runs = json.load(open(idx_p))["runs"] if os.path.exists(idx_p) else []
    me = out[0]["properties"].get("run_name") if out else None
    for r in runs:
        p = os.path.join(DATA, r["run"], "new_water.geojson")
        if r["run"] == me or not os.path.exists(p):
            continue
        og = [shape(f["geometry"]) for f in json.load(open(p))["features"]]
        if not og:
            continue
        t = STRtree(og)
        for f in out:
            g = shape(f["geometry"])
            if any(g.intersects(og[int(i)]) for i in t.query(g)):
                f["properties"].setdefault("also_in", []).append(r["run"])


def reclass(run):
    """Classify an existing run again with the current rules (no Earth Engine)."""
    p = os.path.join(DATA, run, "new_water.geojson")
    fc = json.load(open(p))
    out, R = fc["features"], fc.get("request") or {}
    for f in out:
        f["properties"]["run_name"] = run
        f["properties"].pop("also_in", None)
    classify(out)
    for f in out:
        f["properties"].pop("run_name", None)
    ids = {f["properties"]["id"] for f in out}
    json.dump(fc, open(p, "w"), separators=(",", ":"))
    def r4(cs): return [round(cs[0], 4), round(cs[1], 4)] if isinstance(cs[0], float) else [r4(x) for x in cs]
    light = [{"type": "Feature", "properties": f["properties"], "geometry": {"type": f["geometry"]["type"], "coordinates": r4(f["geometry"]["coordinates"])}}
             for f in out if f["properties"]["nile"]]
    json.dump({"type": "FeatureCollection", "request": R, "features": light}, open(os.path.join(DATA, run, "new_water_nile.geojson"), "w"), separators=(",", ":"))
    by = {}
    for f in out:
        q = f["properties"]; key = q["class"] + (" (Nile basin)" if q["nile"] else " (outside the Nile basin)")
        by.setdefault(key, [0, 0.0]); by[key][0] += 1; by[key][1] += q["area_ha"]
    sp = os.path.join(DATA, run, "summary.json")
    summ = json.load(open(sp)) if os.path.exists(sp) else {}
    summ.update(by_class={c: {"n": v[0], "ha": round(v[1], 1)} for c, v in sorted(by.items())},
                alerts=sum(f["properties"]["alert"] for f in out), reclassified=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"))
    json.dump(summ, open(sp, "w"), indent=1)
    R.setdefault("season", "wet" if R.get("end", "")[5:7] in ("09", "10", "11", "12") else "")
    write_index(R, run, out, dict(summ, generated=summ.get("generated", "")))
    print(json.dumps({k: summ[k] for k in ("by_class", "alerts")}, indent=1), len(ids))


if __name__ == "__main__":
    if sys.argv[1] == "shard":
        shard(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1] == "merge":
        merge()
    elif sys.argv[1] == "reclass":
        reclass(sys.argv[2])
