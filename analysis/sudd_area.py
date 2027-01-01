"""Monthly flooded share of the Sudd (4-5), the Machar marshes (6-6) and the lower Bahr el Ghazal
swamps (5-5) from MODIS 8-day surface reflectance (MOD09A1, 500 m), via Earth Engine.

Water (open or flooded vegetation): MNDWI > 0, or LSWI - EVI > 0.05 with EVI < 0.3 (the flooding rule
of Xiao et al. 2006 used for wetland inundation). Only clear pixels count (state QA: no cloud, no
shadow). Each 8-day image gives the water share of the clear part of each zone; the month is the
median of the images with at least 40% of the zone clear, else the gap is filled from the months on
either side. Output: data/basin/sudd_area.json. Changes no existing file.
"""
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONES = ("4-5", "6-6", "5-5")


def retry(fn, tries=6):
    for k in range(tries):
        try:
            return fn()
        except Exception as e:
            if k == tries - 1:
                raise
            print("retry", k + 1, str(e)[:160], flush=True)
            time.sleep(15 * (k + 1))


def main():
    import ee
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
    gj = json.load(open(os.path.join(ROOT, "data", "endisi", "map", "nile_subbasins.geojson")))
    feats, area = [], {}
    for f in gj["features"]:
        zid = f["properties"]["name"].split(" ")[0]
        if zid in ZONES:
            g = ee.Geometry(f["geometry"], None, False)
            feats.append(ee.Feature(g, {"zone": zid}))
    fc = ee.FeatureCollection(feats)
    for z in json.load(open(os.path.join(ROOT, "data", "basin", "nile_rain.json")))["zones"]:
        if z["id"] in ZONES:
            area[z["id"]] = z["area_km2"]

    col = ee.ImageCollection("MODIS/061/MOD09A1")

    def water(img):
        s = img.select(["sur_refl_b01", "sur_refl_b02", "sur_refl_b03", "sur_refl_b04", "sur_refl_b06"]).multiply(0.0001)
        red, nir, blue, green, sw = [s.select(i) for i in range(5)]
        qa = img.select("StateQA")
        clear = qa.bitwiseAnd(3).eq(0).And(qa.bitwiseAnd(4).eq(0))
        mndwi = green.subtract(sw).divide(green.add(sw))
        lswi = nir.subtract(sw).divide(nir.add(sw))
        evi = nir.subtract(red).multiply(2.5).divide(nir.add(red.multiply(6)).subtract(blue.multiply(7.5)).add(1))
        w = mndwi.gt(0).Or(lswi.subtract(evi).gt(0.05).And(evi.lt(0.3)))
        return w.updateMask(clear).unmask(-1).rename("w")

    last = retry(lambda: ee.Date(col.aggregate_max("system:time_start")).format("YYYY-MM-dd").getInfo())
    print("MODIS to", last, flush=True)
    obs = {z: {} for z in ZONES}
    for y in range(2000, int(last[:4]) + 1):
        yc = col.filterDate(f"{y}-01-01", f"{y + 1}-01-01").sort("system:time_start")
        dates = retry(lambda: yc.aggregate_array("system:time_start").getInfo())
        if not dates:
            continue
        img = yc.map(water).toBands()
        nb = len(dates)
        # per band: share of water among clear pixels, and share of clear pixels
        wimg = img.eq(1).rename(["w%03d" % k for k in range(nb)])
        cimg = img.gte(0).rename(["c%03d" % k for k in range(nb)])
        out = retry(lambda: wimg.addBands(cimg).reduceRegions(fc, ee.Reducer.mean(), 1000).getInfo())
        for f in out["features"]:
            p = f["properties"]
            for k, t in enumerate(dates):
                w, c = p.get("w%03d" % k), p.get("c%03d" % k)
                if w is None or not c:
                    continue
                m = time.strftime("%Y-%m", time.gmtime(t / 1000))
                obs[p["zone"]].setdefault(m, []).append((w / c, c))
        print("done", y, nb, "images", flush=True)

    months = sorted({m for z in obs.values() for m in z})
    res = {}
    for z in ZONES:
        vals = []
        for m in months:
            good = sorted(v[0] for v in obs[z].get(m, []) if v[1] >= 0.4)
            vals.append(good[len(good) // 2] if good else None)
        # fill gaps linearly between known months
        idx = [i for i, v in enumerate(vals) if v is not None]
        for i, v in enumerate(vals):
            if v is None and idx:
                lo = max([j for j in idx if j < i], default=None)
                hi = min([j for j in idx if j > i], default=None)
                if lo is not None and hi is not None:
                    vals[i] = vals[lo] + (vals[hi] - vals[lo]) * (i - lo) / (hi - lo)
                else:
                    vals[i] = vals[lo if lo is not None else hi]
        res[z] = dict(area_km2=area.get(z), water_share=[None if v is None else round(v, 4) for v in vals],
                      flooded_km2=[None if v is None or not area.get(z) else round(v * area[z]) for v in vals],
                      filled=[m for m in months if not [1 for v in obs[z].get(m, []) if v[1] >= 0.4]])
    json.dump(dict(generated=time.strftime("%Y-%m-%d"), source="MODIS MOD09A1 v061 8-day 500 m via Earth Engine; water = MNDWI>0 or (LSWI-EVI>0.05 and EVI<0.3), clear pixels only",
                   months=months, zones=res), open(os.path.join(ROOT, "data", "basin", "sudd_area.json"), "w"), separators=(",", ":"))
    print("wrote sudd_area.json", len(months), "months", flush=True)


if __name__ == "__main__":
    main()
