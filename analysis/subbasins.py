"""Sub-basins for the tab 3 map: HydroBASINS level 6 (Lehner & Grill 2013) over the analysed river network.

Each sub-basin is named after the longest analysed river branch inside it and given its river system
(Blue Nile, Baro-Akobo-Sobat, Tekeze-Atbara, Mereb-Gash, Other) by the length of branches it holds.
Writes data/endisi/map/subbasins.geojson and data/endisi/map/basins_major.geojson (the systems, dissolved).
Run in GitHub Actions (reads HydroBASINS from the Earth Engine catalogue).
"""
import json, os
from shapely.geometry import shape, mapping, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = os.path.join(ROOT, "data", "endisi", "map")
SYS_NAME = {"Blue": "Blue Nile (Abay)", "Baro-Akobo-Sobat": "Baro-Akobo-Sobat", "Tekeze-Atbara": "Tekeze-Atbara",
            "Mereb-Gash": "Mereb-Gash", "Other": "Other (White Nile tributaries)"}


def rnd(g, nd=4):
    def r(c):
        return [r(x) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], nd), round(c[1], nd)]
    m = mapping(g); m["coordinates"] = r(m["coordinates"]); return m


def main():
    # analysed branches: the first network (rivers.geojson, system from its run group) and v2 (sys property)
    lines = []
    for f in ("rivers_v2.geojson", "rivers_v2_s3.geojson"):
        p = os.path.join(MAP, f)
        if os.path.exists(p):
            for ft in json.load(open(p))["features"]:
                pr = ft["properties"]
                lines.append((shape(ft["geometry"]), pr.get("sys") or "Other", pr.get("name") or "", pr.get("ord") or 0))
    # the first network carries only its tile id; its river comes from river_tiles.json (main stem tiles weigh more)
    rt = json.load(open(os.path.join(ROOT, "data", "endisi", "river_tiles.json")))
    t_main = {t: r for r, v in rt.items() for t in v.get("main", [])}
    t_all = {t: r for r, v in rt.items() for t in v.get("all", [])}
    for ft in json.load(open(os.path.join(MAP, "rivers.geojson")))["features"]:
        t = ft["properties"].get("t")
        nm = t_main.get(t) or t_all.get(t) or ""
        lines.append((shape(ft["geometry"]), "", nm, 20 if t in t_main else 8))   # curated names win over v2 names
    allg = unary_union([g for g, *_ in lines])
    x0, y0, x1, y1 = allg.bounds
    area = box(x0 - 0.3, y0 - 0.3, x1 + 0.3, y1 + 0.3)
    print("network bounds", [round(v, 2) for v in (x0, y0, x1, y1)], "branches", len(lines), flush=True)

    # HydroBASINS level 6 from the Earth Engine catalogue (data.hydrosheds.org refuses downloads from GitHub runners)
    import ee
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
    fc = (ee.FeatureCollection("WWF/HydroSHEDS/v1/Basins/hybas_6")
          .filterBounds(ee.Geometry.Rectangle([x0 - 0.3, y0 - 0.3, x1 + 0.3, y1 + 0.3]))
          .map(lambda f: f.simplify(200).select(["HYBAS_ID", "MAIN_BAS", "SUB_AREA", "UP_AREA"])))
    rows = fc.getInfo()["features"]
    print("HydroBASINS level 6 polygons in the box:", len(rows), flush=True)
    tree = STRtree([g for g, *_ in lines])
    feats = []
    for row in rows:
        g = shape(row["geometry"]).buffer(0)
        if not g.intersects(area):
            continue
        rec = row["properties"]
        idx = tree.query(g)
        L = {}; S = {}; hit = False
        for i in idx:
            lg, sysn, nm, o = lines[i]
            inter = lg.intersection(g)
            if inter.is_empty:
                continue
            ln = inter.length; hit = True
            if sysn:
                S[sysn] = S.get(sysn, 0) + ln
            if nm:
                L[nm] = L.get(nm, 0) + ln * (1 + o)
        if not hit:
            continue                                    # outside the analysed network
        sysn = max(S, key=S.get) if S else ""
        feats.append({"type": "Feature", "geometry": None, "_g": g.simplify(0.003, preserve_topology=True),
                      "properties": {"id": int(rec["HYBAS_ID"]), "sys": sysn, "system": SYS_NAME.get(sysn, ""),
                                     "river": max(L, key=L.get) if L else "", "area_km2": round(float(rec["SUB_AREA"])),
                                     "up_km2": round(float(rec["UP_AREA"])), "main_bas": int(rec["MAIN_BAS"])}})
    # sub-basins with no analysed branch inside take the system of the neighbour they share most border with
    for f in feats:
        if not f["properties"]["sys"]:
            best = max((x for x in feats if x["properties"]["sys"]), default=None,
                       key=lambda x: f["_g"].buffer(0.01).intersection(x["_g"]).area)
            if best is not None and f["_g"].buffer(0.01).intersects(best["_g"]):
                f["properties"]["sys"] = best["properties"]["sys"]; f["properties"]["system"] = best["properties"]["system"]
    out = []
    for f in feats:
        f["geometry"] = rnd(f.pop("_g")); out.append(f)
    src = "HydroBASINS level 6 (Lehner & Grill 2013, www.hydrosheds.org)"
    json.dump({"type": "FeatureCollection", "source": src, "features": out},
              open(os.path.join(MAP, "subbasins.geojson"), "w"), separators=(",", ":"))
    major = []
    for s in sorted({f["properties"]["sys"] for f in out if f["properties"]["sys"]}):
        u = unary_union([shape(f["geometry"]).buffer(0) for f in out if f["properties"]["sys"] == s]).simplify(0.01)
        major.append({"type": "Feature", "geometry": rnd(u, 3), "properties": {"sys": s, "system": SYS_NAME.get(s, s),
                      "area_km2": sum(f["properties"]["area_km2"] for f in out if f["properties"]["sys"] == s)}})
    json.dump({"type": "FeatureCollection", "source": src, "features": major},
              open(os.path.join(MAP, "basins_major.geojson"), "w"), separators=(",", ":"))
    print("sub-basins", len(out), "systems", [(m["properties"]["sys"], m["properties"]["area_km2"]) for m in major])


if __name__ == "__main__":
    main()
