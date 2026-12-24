"""Corridors for change detection on rivers of the v2 network that the first runs did not cover.

Input : the unpacked KMZ "Ethiopia Nile Basin Rivers v2 (corrected)" (folder with doc.kml).
Keeps : Strahler 4+ reaches (the KMZ's main file), minus routing paths through lakes/reservoirs.
Builds: a 500 m corridor each side, MINUS every corridor of the first runs (tiles_corridor.geojson),
        cut on the same 10 km grid as the first tiles. New tile ids: V<row+100>_<col+100>, so the
        grid can run south and west of the first one without touching its T ids.
Writes (the first files are left as they are):
  data/endisi/tiles_corridor_v2.geojson  one feature per new tile (corridor polygon)
  data/endisi/river_tiles_v2.json         group -> tile ids
  data/endisi/map/rivers_v2.geojson       the v2 reaches used, for maps and the river-channel rule
Usage: python3 -I analysis/v2_corridors.py /path/to/unpacked_kmz [s3]
  s3: Strahler 3 reaches (the KMZ's "minor" files), minus the first AND the v2 Strahler 4+ corridors;
      tiles W<row+100>_<col+100>, files *_s3, groups <name>_s3.
"""
import json, os, re, sys, collections
from shapely.geometry import LineString, box, mapping, shape
from shapely.ops import unary_union, transform
from shapely.strtree import STRtree
import pyproj

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "endisi")
# grid of the first tiles (centres): lat = LAT0 + DLAT*row, lon = LON0 + DLON*col
LAT0, DLAT, LON0, DLON = 7.9041, 0.09055, 34.0139, 0.09142
GROUPS = {"Blue": ("Abay_v2gaps", "Abay (Blue Nile) – v2 gaps", "أباي – تكملة شبكة v2"),
          "Baro-Akobo-Sobat": ("BaroAkobo_v2", "Baro–Akobo–Sobat – v2 network", "بارو-أكوبو-السوباط – شبكة v2"),
          "Tekeze-Atbara": ("TekezeAtbara_v2gaps", "Tekeze–Atbara – v2 gaps", "تكزي-عطبرة – تكملة شبكة v2"),
          "Mereb-Gash": ("MerebGash_v2gaps", "Mereb–Gash – v2 gaps", "مريب-القاش – تكملة شبكة v2"),
          "Other": ("WhiteNileTribs_v2", "Direct White Nile tributaries – v2 network", "روافد النيل الأبيض – شبكة v2")}

fwd = pyproj.Transformer.from_crs(4326, 32637, always_xy=True).transform
inv = pyproj.Transformer.from_crs(32637, 4326, always_xy=True).transform


def sysname(a):
    s = a.get("SYSTEM_NAME") or ""
    for k in GROUPS:
        if s.startswith(k.split("-")[0]):
            return k
    return "Other"


def main(kdir, mode="s4"):
    s3 = mode == "s3"
    PRE, SUF = ("W", "_s3") if s3 else ("V", "")
    import glob as _g
    texts = ([open(f, encoding="utf-8").read() for f in sorted(_g.glob(os.path.join(kdir, "files", "n_*_min_*.kml")))]
             if s3 else [open(os.path.join(kdir, "doc.kml"), encoding="utf-8").read()])
    reaches = []
    for p in (q for doc in texts for q in re.findall(r"<Placemark>(.*?)</Placemark>", doc, re.S)):
        a = dict(re.findall(r'<SimpleData name="([^"]+)">([^<]*)</SimpleData>', p))
        if "SEG_ID" not in a or "lake or reservoir" in a.get("CONF_NOTE", ""):
            continue
        if s3 and int(a.get("ORD_STRA") or 0) != 3:
            continue
        for c in re.findall(r"<coordinates>(.*?)</coordinates>", p, re.S):
            xy = [tuple(map(float, s.split(",")[:2])) for s in c.split()]
            if len(xy) > 1:
                reaches.append((a, transform(fwd, LineString(xy))))
    print("v2 Strahler", "3" if s3 else "4+", "reaches:", len(reaches))

    oldp = [transform(fwd, shape(f["geometry"])).buffer(0)
            for fn in (["tiles_corridor.geojson", "tiles_corridor_v2.geojson"] if s3 else ["tiles_corridor.geojson"])
            for f in json.load(open(os.path.join(DATA, fn)))["features"]]
    otree = STRtree(oldp)
    old = unary_union(oldp)
    tiles = collections.defaultdict(lambda: {"polys": [], "km": collections.Counter(), "names": collections.Counter(), "low": 0.0})
    used = []
    for a, ln in reaches:
        buf = ln.buffer(500, cap_style=1)
        near = [oldp[i] for i in otree.query(buf)]
        nu = unary_union(near) if near else None
        corr = buf.difference(nu) if nu is not None else buf
        if corr.is_empty or corr.area < 1e4:
            continue
        part = ln.difference(nu) if nu is not None else ln
        if part.is_empty:
            continue
        used.append((a, part))
        g = sysname(a)
        lon_min, lat_min, lon_max, lat_max = transform(inv, corr).bounds
        for r in range(int((lat_min - LAT0) / DLAT) - 1, int((lat_max - LAT0) / DLAT) + 2):
            for c in range(int((lon_min - LON0) / DLON) - 1, int((lon_max - LON0) / DLON) + 2):
                cell = transform(fwd, box(LON0 + (c - .5) * DLON, LAT0 + (r - .5) * DLAT, LON0 + (c + .5) * DLON, LAT0 + (r + .5) * DLAT))
                piece = corr.intersection(cell)
                if piece.is_empty or piece.area < 1e4:
                    continue
                t = tiles[(r, c)]
                t["polys"].append(piece)
                L = part.intersection(cell).length / 1000
                t["km"][g] += L
                nm = a.get("RIVER_NAME") or a.get("PRIM_TRIB_NAME") or ""
                if nm:
                    t["names"][nm] += L
                if a.get("CONFIDENCE") == "Low":
                    t["low"] += L
    feats, groups = [], collections.defaultdict(list)
    for (r, c), t in sorted(tiles.items()):
        geom = unary_union(t["polys"]).buffer(0)
        if geom.area < 5e4:           # under 5 ha of corridor: not worth a tile
            continue
        g = t["km"].most_common(1)[0][0]
        tid = f"{PRE}{r + 100:03d}_{c + 100:03d}"
        km = sum(t["km"].values())
        feats.append({"type": "Feature", "geometry": mapping(transform(inv, geom).simplify(1e-5)),
                      "properties": {"tile_id": tid, "network": "v2" + SUF, "group": GROUPS[g][0] + SUF,
                                     "rivers": ", ".join(n for n, _ in t["names"].most_common(3)) or None,
                                     "river_km": round(km, 1), "corr_km2": round(geom.area / 1e6, 2),
                                     "low_conf_share": round(t["low"] / km, 2) if km else 0,
                                     "lon": round(LON0 + c * DLON, 4), "lat": round(LAT0 + r * DLAT, 4)}})
        groups[GROUPS[g][0] + SUF].append(tid)
    json.dump({"type": "FeatureCollection", "features": feats}, open(os.path.join(DATA, f"tiles_corridor_v2{SUF}.geojson"), "w"), separators=(",", ":"))
    labels = {v[0] + SUF: {"en": v[1] + (", Strahler 3" if s3 else ""), "ar": v[2] + (" (درجة 3)" if s3 else "")} for v in GROUPS.values()}
    json.dump({k: {"all": sorted(v), "label": labels[k]} for k, v in groups.items()}, open(os.path.join(DATA, f"river_tiles_v2{SUF}.json"), "w"), ensure_ascii=False, indent=1)
    lines = [{"type": "Feature", "geometry": mapping(transform(inv, ln).simplify(1e-4)),
              "properties": {"name": a.get("RIVER_NAME") or None, "sys": sysname(a), "conf": a.get("CONFIDENCE"),
                             "ord": int(a.get("ORD_STRA") or 0), "seg": int(a["SEG_ID"])}} for a, ln in used]
    os.makedirs(os.path.join(DATA, "map"), exist_ok=True)
    json.dump({"type": "FeatureCollection", "source": "Ethiopia Nile Basin Rivers v2 (corrected), " + ("Strahler 3, outside the first and the v2 Strahler 4+ corridors" if s3 else "Strahler 4+, outside the first corridors"),
               "features": lines}, open(os.path.join(DATA, "map", f"rivers_v2{SUF}.geojson"), "w"), separators=(",", ":"))
    # tab 3 map layers: V tiles and v2 river lines are added beside the first ones (T entries untouched)
    tp, rp = os.path.join(DATA, "map", "tiles.json"), os.path.join(DATA, "map", "rivers.geojson")
    tj = {k: v for k, v in json.load(open(tp)).items() if not k.startswith(PRE)}
    rj = json.load(open(rp))
    rj["features"] = [f for f in rj["features"] if not str(f["properties"].get("t", "")).startswith(PRE)]
    for f in feats:
        g = shape(f["geometry"])
        ring = list(g.minimum_rotated_rectangle.exterior.coords)[:4]
        tj[f["properties"]["tile_id"]] = [[round(x, 4), round(y, 4)] for x, y in ring]
    ftree = STRtree([shape(f["geometry"]) for f in feats])
    for a, ln in used:
        lg = transform(inv, ln)
        for i in ftree.query(lg):
            piece = lg.intersection(shape(feats[int(i)]["geometry"]).buffer(0.006))
            if not piece.is_empty and piece.length > 0:
                rj["features"].append({"type": "Feature", "properties": {"t": feats[int(i)]["properties"]["tile_id"]},
                                       "geometry": mapping(piece.simplify(1e-4))})
    json.dump(tj, open(tp, "w"), separators=(",", ":"))
    json.dump(rj, open(rp, "w"), separators=(",", ":"))
    print("new tiles:", len(feats), {k: len(v) for k, v in groups.items()})
    print("corridor km2:", round(sum(f["properties"]["corr_km2"] for f in feats)), "| river km:", round(sum(f["properties"]["river_km"] for f in feats)))
    print("overlap with first corridors (m2):", round(sum(transform(fwd, shape(f["geometry"])).intersection(old).area for f in feats)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "s4")
