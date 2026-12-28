"""Fill the White Nile part of Ethiopia (Baro-Akobo-Sobat) in the ministry's sub-basin layer of tab 3.

The ministry's SubBasin.shp draws the White Nile basin mostly inside Sudan, so inside Ethiopia it covers only a
thin strip. Here the Nile's HydroBASINS level-6 polygons (MAIN_BAS 1060034260) inside Ethiopia, minus the
ministry's Abay-Blue Nile and Tekeze-Atbara, are added to the ministry's White Nile. Slivers under 200 km2
(boundary mismatches) are dropped. Updates data/endisi/map/subbasins_ministry.geojson.
"""
import json, os
import ee, pyproj
from shapely.geometry import shape, mapping, MultiPolygon, Polygon
from shapely.ops import unary_union, transform

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = os.path.join(ROOT, "data", "endisi", "map")
to_m = pyproj.Transformer.from_crs(4326, 32637, always_xy=True).transform
km2 = lambda g: transform(to_m, g).area / 1e6


def rnd(c, nd=4):
    return [rnd(x, nd) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], nd), round(c[1], nd)]


def main():
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
    eth = shape(json.load(open(os.path.join(MAP, "ethiopia.geojson")))["features"][0]["geometry"]).buffer(0)
    x0, y0, x1, y1 = eth.bounds
    fc = (ee.FeatureCollection("WWF/HydroSHEDS/v1/Basins/hybas_6").filterBounds(ee.Geometry.Rectangle([x0, y0, x1, y1]))
          .filter(ee.Filter.eq("MAIN_BAS", 1060034260)))
    nile = shape(fc.geometry().dissolve(100).simplify(200).getInfo()).buffer(0)
    path = os.path.join(MAP, "subbasins_ministry.geojson")
    d = json.load(open(path))
    by = {f["properties"]["name"]: shape(f["geometry"]).buffer(0) for f in d["features"]}
    rest = nile.intersection(eth).difference(by["Abay-Blue Nile"].buffer(0.003)).difference(by["Tekeze-Atbara"].buffer(0.003))
    parts = [p for p in (rest.geoms if hasattr(rest, "geoms") else [rest]) if isinstance(p, Polygon) and km2(p) >= 200]
    wn = unary_union([by.get("White Nile", Polygon())] + parts).buffer(0.002).buffer(-0.002).intersection(eth)
    wn = wn.simplify(0.002, preserve_topology=True)
    for f in d["features"]:
        if f["properties"]["name"] == "White Nile":
            m = mapping(wn); m["coordinates"] = rnd(m["coordinates"]); f["geometry"] = m
            f["properties"]["area_in_eth_km2"] = round(km2(wn))
            f["properties"]["note"] = "inside Ethiopia completed with HydroBASINS level 6 (Baro-Akobo-Sobat)"
    d["source"] = d["source"].split(";")[0] + "; clipped to Ethiopia (Natural Earth); White Nile inside Ethiopia completed with HydroBASINS level 6"
    json.dump(d, open(path, "w"), separators=(",", ":"), ensure_ascii=False)
    print("Nile in Ethiopia", round(km2(nile.intersection(eth))), "km2; White Nile now", round(km2(wn)), "km2;",
          "added parts", [round(km2(p)) for p in parts])


if __name__ == "__main__":
    main()
