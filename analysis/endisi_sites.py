"""
Turn ENDISI detections into review sites: filter with Dynamic World (and keep Sentinel-1 as context),
merge nearby polygons into sites, and save Sentinel-2 images of four seasons for each site,
for engineers to compare by eye on the change-sites page.

Reads  data/endisi/request.json  (group) and data/endisi/<group>/{summary.json,new_builtup.geojson}
Writes data/endisi/<group>/sites/sites.json, data/endisi/<group>/sites/<site>_<k>.png,
       data/endisi/sites_index.json

Filter (calibrated on the Abay main-stem test; check it on every new river):
  keep a polygon if  water < 0.2  and one of
    - Dynamic World bare+built rose by >= 0.15 (year 2 vs year 1)
    - Dynamic World built >= 0.4 in year 2
    - trees fell by >= 0.15 AND wet-season (Jun-Sep) bare+built rose by >= 0.15
"""
import json, math, os, datetime as dt
import ee
from shapely.geometry import shape, mapping
from shapely.ops import unary_union

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "endisi")
DWB = ["water", "trees", "crops", "built", "bare"]
MERGE_M = 300
HALF_M, PX = 750, 500


def init():
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)


def add_months(d, m):
    y, mo = divmod(d.month - 1 + m, 12)
    return dt.date(d.year + y, mo + 1, 1)


def dwmean(a, b):
    return ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterDate(a, ee.Date(b).advance(1, "day")).select(DWB).mean()


def wetbb(year):
    return ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterDate(f"{year}-06-01", f"{year}-09-30") \
        .select(["bare", "built"]).mean().reduce(ee.Reducer.sum())


def s1(a, b):
    return (ee.ImageCollection("COPERNICUS/S1_GRD").filterDate(a, ee.Date(b).advance(1, "day"))
            .filter(ee.Filter.eq("instrumentMode", "IW"))
            .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH")).select(["VV", "VH"]).median())


def s2vis(box, a, b):
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    col = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(box).filterDate(a, ee.Date(b).advance(1, "day"))
           .linkCollection(cs, ["cs_cdf"]).map(lambda i: i.updateMask(i.select("cs_cdf").gte(0.6))))
    return col.median().visualize(bands=["B4", "B3", "B2"], min=0, max=3000, gamma=1.3), col.size()


def main():
    req = json.load(open(os.environ.get("REQUEST") or os.path.join(DATA, "request.json")))
    group = req["group"]
    gdir = os.path.join(DATA, group)
    summ = json.load(open(os.path.join(gdir, "summary.json")))
    polys = json.load(open(os.path.join(gdir, "new_builtup.geojson")))["features"]
    out = os.path.join(gdir, "sites")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        os.remove(os.path.join(out, f))
    init()
    (a1, b1), (a2, b2) = summ["base"], summ["comp"]
    y1, y2 = int(b1[:4]), int(b2[:4])
    img = ee.Image.cat([dwmean(a1, b1).rename([k + "_1" for k in DWB]), dwmean(a2, b2).rename([k + "_2" for k in DWB]),
                        wetbb(y1).rename("wet_1"), wetbb(y2).rename("wet_2"),
                        s1(a1, b1).rename(["VV_1", "VH_1"]), s1(a2, b2).rename(["VV_2", "VH_2"])])

    # features, 200 polygons per request
    feats = []
    for i in range(0, len(polys), 200):
        fc = ee.FeatureCollection([ee.Feature(ee.Geometry(p["geometry"]), {"k": i + j}) for j, p in enumerate(polys[i:i + 200])])
        feats += img.reduceRegions(fc, ee.Reducer.mean(), scale=10, tileScale=4).getInfo()["features"]
    kept = []
    for f in feats:
        q = f["properties"]
        g = lambda k: q.get(k) or 0.0
        dbb = g("bare_2") + g("built_2") - g("bare_1") - g("built_1")
        water = max(g("water_1"), g("water_2"))
        rule = None
        if water < 0.2:
            if dbb >= 0.15:
                rule = "bare/built rise"
            elif g("built_2") >= 0.4:
                rule = "built"
            elif g("trees_2") - g("trees_1") <= -0.15 and g("wet_2") - g("wet_1") >= 0.15:
                rule = "trees cleared, stays bare in rains"
        if rule:
            p = polys[q["k"]]
            kept.append({"geom": shape(p["geometry"]), "rule": rule, "area_ha": p["properties"]["area_ha"],
                         "tile_id": p["properties"]["tile_id"],
                         "m": {"d_bare_built": round(dbb, 3), "built_2": round(g("built_2"), 3),
                               "d_trees": round(g("trees_2") - g("trees_1"), 3), "water": round(water, 3),
                               "d_wet_bare_built": round(g("wet_2") - g("wet_1"), 3),
                               "dVV_dB": round(g("VV_2") - g("VV_1"), 2), "dVH_dB": round(g("VH_2") - g("VH_1"), 2)}})
    print(f"{group}: {len(polys)} polygons, {len(kept)} kept", flush=True)

    # merge kept polygons within MERGE_M into sites (degrees ~ metres / 111 km)
    groups = []
    for k in kept:
        hit = [s for s in groups if s["geom"].distance(k["geom"]) * 111000 < MERGE_M]
        for s in hit:
            groups.remove(s)
            k = {"geom": unary_union([k["geom"], s["geom"]]), "rule": s["rule"] if s["area_ha"] > k["area_ha"] else k["rule"],
                 "area_ha": k["area_ha"] + s["area_ha"], "tile_id": k["tile_id"],
                 "m": s["m"] if s["area_ha"] > k["area_ha"] else k["m"]}
        groups.append(k)
    groups.sort(key=lambda s: -s["area_ha"])

    # four seasons: 2nd and 4th quarter of each year
    d1, d2 = dt.date.fromisoformat(a1), dt.date.fromisoformat(a2)
    seasons = []
    for d in (d1, d2):
        for q in (1, 3):
            s0, s1_ = add_months(d, 3 * q), add_months(d, 3 * q + 3) - dt.timedelta(days=1)
            seasons.append((s0.isoformat(), min(s1_, dt.date.today()).isoformat(), s0.strftime("%b %Y") + "–" + s1_.strftime("%b %Y")))
    sites = []
    for n, s in enumerate(groups, 1):
        c = s["geom"].centroid
        lon, lat = c.x, c.y
        dy, dx = HALF_M / 110540, HALF_M / (111320 * math.cos(math.radians(lat)))
        box = ee.Geometry.Rectangle([lon - dx, lat - dy, lon + dx, lat + dy])
        imgs = []
        for k, (a, b, label) in enumerate(seasons, 1):
            vis, nimg = s2vis(box, a, b)
            png = ee.data.computePixels({"expression": vis, "fileFormat": "PNG",
                "grid": {"dimensions": {"width": PX, "height": PX},
                         "affineTransform": {"scaleX": 2 * dx / PX, "shearX": 0, "translateX": lon - dx,
                                             "shearY": 0, "scaleY": -2 * dy / PX, "translateY": lat + dy},
                         "crsCode": "EPSG:4326"}})
            name = f"site{n:03d}_{k}.png"
            open(os.path.join(out, name), "wb").write(png)
            imgs.append({"file": name, "label": label})
        geo = s["geom"].simplify(0.00003)
        parts_ = [geo] if geo.geom_type == "Polygon" else list(getattr(geo, "geoms", []))
        rings = [[[round(x, 6), round(y, 6)] for x, y in p.exterior.coords] for p in parts_ if p.geom_type == "Polygon"]
        sites.append({"id": f"{group}-{n:03d}", "n": n, "lat": round(lat, 5), "lon": round(lon, 5),
                      "bounds": [round(lon - dx, 6), round(lat - dy, 6), round(lon + dx, 6), round(lat + dy, 6)],
                      "outline": rings,
                      "area_ha": round(s["area_ha"], 2), "tile_id": s["tile_id"], "rule": s["rule"],
                      "metrics": s["m"], "images": imgs, "window_m": 2 * HALF_M})
        print(f"  site {n}: {lat:.4f}, {lon:.4f}, {s['area_ha']:.2f} ha, {s['rule']}", flush=True)
    if req.get("rivers_file"):   # v2 runs: name and confidence of the nearest river course
        from shapely.strtree import STRtree
        from shapely.geometry import Point
        rf = json.load(open(os.path.join(DATA, os.path.normpath(req["rivers_file"]).lstrip("./"))))["features"]
        rg = [shape(f["geometry"]) for f in rf]
        rt = STRtree(rg)
        for st in sites:
            pt = Point(st["lon"], st["lat"])
            near = [int(i) for i in rt.query(pt.buffer(0.01))]
            if near:
                j = min(near, key=lambda i: rg[i].distance(pt))
                st["river"] = rf[j]["properties"].get("name")
                st["river_conf"] = rf[j]["properties"].get("conf")
    json.dump({"group": group, "label": req.get("label", group), "base": summ["base"], "comp": summ["comp"], "thr": summ["thr_used"],
               "tiles": summ["tiles"], "polygons": len(polys), "kept_polygons": len(kept),
               "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "sites": sites},
              open(os.path.join(out, "sites.json"), "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
