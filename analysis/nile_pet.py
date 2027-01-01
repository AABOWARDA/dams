"""Monthly potential evaporation (TerraClimate, via Earth Engine) for the Nile sub-basins that
the second version of the Nile-to-Nasser balance models with rain: Bahr el Jebel (4-x),
Baro-Akobo-Sobat (6-x), Tekeze-Setit-Atbara (9-x), Dinder (8-14) and Rahad (8-15).

Same source as analysis/basin_forcing.py for the Abay. Months after TerraClimate's last image
use its 1991-2020 mean of the same month (listed in pet_climatology_months).
Output: data/basin/nile_pet.json. Nothing else is changed.
"""
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONES = ("4-", "6-", "9-", "8-14", "8-15")


def retry(fn, tries=5):
    for k in range(tries):
        try:
            return fn()
        except Exception as e:  # Earth Engine is sometimes busy
            if k == tries - 1:
                raise
            print("retry", k + 1, str(e)[:200], flush=True)
            time.sleep(10 * (k + 1))


def main():
    import ee
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)

    gj = json.load(open(os.path.join(ROOT, "data", "endisi", "map", "nile_subbasins.geojson")))
    feats, area = [], {}
    for f in gj["features"]:
        zid = f["properties"]["name"].split(" ")[0]
        if not zid.startswith(ZONES):
            continue
        feats.append(ee.Feature(ee.Geometry(f["geometry"], None, False), {"zone": zid}))
        area[zid] = None
    fc = ee.FeatureCollection(feats)
    print("zones", len(feats), flush=True)

    terra = ee.ImageCollection("IDAHO_EPSCOR/TERRACLIMATE").select("pet")
    tlast = retry(lambda: ee.Date(terra.aggregate_max("system:time_start")).format("YYYY-MM").getInfo())
    rain = json.load(open(os.path.join(ROOT, "data", "basin", "nile_rain.json")))
    months = rain["months"]
    for z in rain["zones"]:
        if z["id"] in area:
            area[z["id"]] = z.get("area_km2")
    print("TerraClimate to", tlast, "rain months", months[0], months[-1], flush=True)

    E = {}
    todo = [m for m in months if m <= tlast]
    for y in sorted({m[:4] for m in todo}):
        ms = [m for m in todo if m[:4] == y]
        col = terra.filterDate(ee.Date.fromYMD(int(y), 1, 1), ee.Date.fromYMD(int(y) + 1, 1, 1)).sort("system:time_start")
        img = col.toBands().multiply(0.1)
        names = retry(lambda: img.bandNames().getInfo())
        img = img.rename(["b%02d" % (k + 1) for k in range(len(names))])
        out = retry(lambda: img.reduceRegions(fc, ee.Reducer.mean(), 4638).getInfo())
        for f in out["features"]:
            p = f["properties"]
            for k, m in enumerate(ms):
                v = p.get("b%02d" % (k + 1))
                E.setdefault(m, {})[p["zone"]] = None if v is None else round(v, 1)
        print("done", y, len(names), "months", flush=True)

    # 1991-2020 mean of each month for the months TerraClimate has not reached yet
    clim = {}
    for z in area:
        for mo in range(1, 13):
            v = [E[m][z] for m in E if int(m[5:]) == mo and "1991" <= m[:4] <= "2020" and E[m].get(z) is not None]
            clim[(z, mo)] = round(sum(v) / len(v), 1) if v else None
    filled = []
    for m in months:
        if m not in E:
            E[m] = {z: clim[(z, int(m[5:]))] for z in area}
            filled.append(m)

    zones = [dict(id=z, area_km2=area[z], pet_mm=[E[m].get(z) for m in months]) for z in sorted(area)]
    out = dict(generated=time.strftime("%Y-%m-%d"), source="TerraClimate potential evaporation (IDAHO_EPSCOR/TERRACLIMATE), zone means",
               terraclimate_to=tlast, pet_climatology_months=filled, months=months, zones=zones)
    json.dump(out, open(os.path.join(ROOT, "data", "basin", "nile_pet.json"), "w"), separators=(",", ":"))
    print("wrote nile_pet.json", len(zones), "zones", len(months), "months;", len(filled), "from climatology", flush=True)


if __name__ == "__main__":
    main()
