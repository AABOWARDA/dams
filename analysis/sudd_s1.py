"""Monthly flooded area of the Sudd (4-5), the Machar marshes (6-6) and the lower Bahr el Ghazal
swamps (5-5) from Sentinel-1 radar (COPERNICUS/S1_GRD, IW, VV), 2015 onward, via Earth Engine.

Radar sees water under vegetation: flooded papyrus and grass send the signal back between the water
surface and the stems ("double bounce"), so VV backscatter rises; open water is smooth, so VV drops.
Per pixel and month (median of all passes, 3x3 median filter, 200 m):
  open water        VV < -18 dB
  flooded vegetation VV at least 3 dB above that pixel's dry reference
dry reference = 10th percentile of VV over February-April of 2016-2017 (my pick; change-detection
thresholds as in the flooded-vegetation literature, not tuned here).
Output: data/basin/sudd_area_s1.json. Changes no existing file.
"""
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONES = ("4-5", "6-6", "5-5")
SCALE = 200


def retry(fn, tries=6):
    for k in range(tries):
        try:
            return fn()
        except Exception as e:
            if k == tries - 1:
                raise
            print("retry", k + 1, str(e)[:160], flush=True)
            time.sleep(20 * (k + 1))


def main():
    import ee
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
    gj = json.load(open(os.path.join(ROOT, "data", "endisi", "map", "nile_subbasins.geojson")))
    feats = []
    for f in gj["features"]:
        zid = f["properties"]["name"].split(" ")[0]
        if zid in ZONES:
            feats.append(ee.Feature(ee.Geometry(f["geometry"], None, False), {"zone": zid}))
    fc = ee.FeatureCollection(feats)
    region = fc.geometry().bounds()
    area = {z["id"]: z["area_km2"] for z in json.load(open(os.path.join(ROOT, "data", "basin", "nile_rain.json")))["zones"] if z["id"] in ZONES}

    s1 = (ee.ImageCollection("COPERNICUS/S1_GRD").filterBounds(region)
          .filter(ee.Filter.eq("instrumentMode", "IW"))
          .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
          .select("VV"))
    dry = s1.filter(ee.Filter.calendarRange(2016, 2017, "year")).filter(ee.Filter.calendarRange(2, 4, "month"))
    ref = dry.reduce(ee.Reducer.percentile([10])).rename("ref")

    def month_img(y, m):
        d0 = ee.Date.fromYMD(y, m, 1)
        col = s1.filterDate(d0, d0.advance(1, "month"))
        vv = col.median().focal_median(1.5, "square", "pixels")
        open_w = vv.lt(-18)
        veg = vv.subtract(ref).gt(3)
        flood = open_w.Or(veg).rename("f")
        seen = vv.mask().rename("s")
        return flood.unmask(0).updateMask(seen).rename("mean"), col.size()

    last = retry(lambda: ee.Date(s1.aggregate_max("system:time_start")).format("YYYY-MM").getInfo())
    print("Sentinel-1 to", last, flush=True)
    res = {z: {} for z in ZONES}
    months = []
    y, m = 2015, 1
    while f"{y}-{m:02d}" <= last:
        key = f"{y}-{m:02d}"
        img, n = month_img(y, m)
        nn = retry(lambda: n.getInfo())
        if nn:
            out = retry(lambda: img.reduceRegions(fc, ee.Reducer.mean(), SCALE, tileScale=8).getInfo())
            for f in out["features"]:
                v = f["properties"].get("mean")
                res[f["properties"]["zone"]][key] = None if v is None else round(v, 4)
        months.append(key)
        print("done", key, "passes", nn, {z: res[z].get(key) for z in ZONES}, flush=True)
        m += 1
        if m == 13:
            y, m = y + 1, 1

    zones = {}
    for z in ZONES:
        share = [res[z].get(m) for m in months]
        zones[z] = dict(area_km2=area.get(z), flooded_share=share,
                        flooded_km2=[None if v is None else round(v * area[z]) for v in share])
    json.dump(dict(generated=time.strftime("%Y-%m-%d"),
                   source="Sentinel-1 GRD IW VV via Earth Engine; open water VV<-18 dB or VV>=3 dB above the pixel's Feb-Apr 2016-2019 10th percentile; 200 m",
                   months=months, zones=zones), open(os.path.join(ROOT, "data", "basin", "sudd_area_s1.json"), "w"), separators=(",", ":"))
    print("wrote sudd_area_s1.json", len(months), "months", flush=True)


if __name__ == "__main__":
    main()
