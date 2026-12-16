"""
Dynamic World and Sentinel-1 features for ENDISI detections, to test whether they separate real change
from false alarms. Reads data/features/request.json:
{"groups": ["Abay_mainstem_year", "Abay_mainstem_year_thr0"],
 "y1": ["2024-12-01","2025-11-30"], "y2": ["2025-12-01","2026-11-30"]}
Writes data/features/features.csv (one row per polygon; rank = by area within its group, as in the chips).
"""
import csv, json, os, ee
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
r = json.load(open(os.path.join(ROOT, "data", "features", "request.json")))
DW = ["water", "trees", "grass", "crops", "shrub_and_scrub", "built", "bare"]


def dw(a, b):
    return ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterDate(a, ee.Date(b).advance(1, "day")).select(DW).mean()


def s1(a, b):
    c = (ee.ImageCollection("COPERNICUS/S1_GRD").filterDate(a, ee.Date(b).advance(1, "day"))
         .filter(ee.Filter.eq("instrumentMode", "IW"))
         .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH")).select(["VV", "VH"]))
    return c.median()


def wet(year):
    return ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterDate(f"{year}-06-01", f"{year}-09-30") \
        .select(["bare", "built"]).mean().reduce(ee.Reducer.sum())


img = ee.Image.cat([wet(2025).rename("wetBB_1"), wet(2026).rename("wetBB_2"),dw(*r["y1"]).rename([f"{k}_1" for k in DW]), dw(*r["y2"]).rename([f"{k}_2" for k in DW]),
                    s1(*r["y1"]).rename(["VV_1", "VH_1"]), s1(*r["y2"]).rename(["VV_2", "VH_2"])])
rows = []
for g in r["groups"]:
    fc = json.load(open(os.path.join(ROOT, "data", "endisi", g, "new_builtup.geojson")))["features"]
    fc = sorted(fc, key=lambda f: -f["properties"]["area_m2"])
    feats = ee.FeatureCollection([ee.Feature(ee.Geometry(f["geometry"]), {"group": g, "rank": i + 1,
            "area_ha": f["properties"]["area_ha"], "dENDISI": f["properties"]["dENDISI"]}) for i, f in enumerate(fc)])
    out = img.reduceRegions(feats, ee.Reducer.mean(), scale=10, tileScale=4) \
        .map(lambda f: f.set("lon", f.geometry().centroid(1).coordinates().get(0),
                             "lat", f.geometry().centroid(1).coordinates().get(1)))
    for f in out.getInfo()["features"]:
        rows.append(f["properties"])
    print(g, len(fc), flush=True)
keys = ["group", "rank", "area_ha", "lat", "lon", "dENDISI"] + [f"{k}_{t}" for k in DW for t in "12"] + ["VV_1", "VV_2", "VH_1", "VH_2", "wetBB_1", "wetBB_2"]
with open(os.path.join(ROOT, "data", "features", "features.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
print("rows", len(rows))
