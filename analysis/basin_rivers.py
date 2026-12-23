"""River network of the Abay (Blue Nile) basin above GERD, for the tab 5 map.

HydroSHEDS Free Flowing Rivers (HydroRIVERS lines with long-term mean discharge), reaches
with an upstream area of at least MIN_UP km2 that touch the sub-basins in abay_forcing.json,
plus the main stem for 40 km below GERD. Output: data/basin/abay_rivers.json
"""
import json, os, sys
from basin_forcing import init, retry, OUT

MIN_UP = 800


def main():
    ee = init()
    F = json.load(open(os.path.join(OUT, "abay_forcing.json")))
    polys = [p for z in F["zones"] for p in z["outline"]]
    basin = ee.Geometry.MultiPolygon(polys).buffer(2000, 500)
    gerd = next(z for z in F["zones"] if z["key"] == "gerd")
    below = ee.Geometry.Point([gerd["lon"], gerd["lat"]]).buffer(40000)
    rv = (ee.FeatureCollection("WWF/HydroSHEDS/v1/FreeFlowingRivers")
          .filterBounds(basin.union(below, 500))
          .filter(ee.Filter.gte("UPLAND_SKM", MIN_UP))
          .select(["UPLAND_SKM", "DIS_AV_CMS", "ORD_STRA"]))
    rv = rv.filter(ee.Filter.Or(ee.Filter.bounds(basin), ee.Filter.gte("UPLAND_SKM", 150000)))
    rv = rv.map(lambda f: f.setGeometry(f.geometry().simplify(250)))
    gj = retry(lambda: rv.getInfo())
    lines = []
    for f in gj["features"]:
        g, p = f["geometry"], f["properties"]
        parts = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
        for c in parts:
            if len(c) >= 2:
                lines.append({"q": round(p["DIS_AV_CMS"], 1), "up": round(p["UPLAND_SKM"]), "o": p.get("ORD_STRA"),
                              "c": [[round(x, 3), round(y, 3)] for x, y in c]})
    json.dump({"source": "HydroSHEDS Free Flowing Rivers (WWF/HydroSHEDS/v1/FreeFlowingRivers); mean discharge DIS_AV_CMS is modelled (WaterGAP), 1971-2000",
               "min_upland_km2": MIN_UP, "lines": lines},
              open(os.path.join(OUT, "abay_rivers.json"), "w"), separators=(",", ":"))
    print("river reaches:", len(lines), "max q", max(l["q"] for l in lines))


if __name__ == "__main__":
    sys.exit(main())
