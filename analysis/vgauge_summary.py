"""Build data/vgauge/summary.json for the Lakes & reservoirs tab from the per-reservoir gauge files.

For each reservoir in data/vgauge/reservoirs.json that has a gauge file:
- monthly series: water area, level from area (raw), level shifted to the altimetry datum, storage
- calibration: where DAHITI altimetry (data/dahiti_lakes.json) overlaps, the level is shifted by the
  median difference (gauge - altimetry) over the overlap; storage is not changed (it comes from area)
- percent full: storage / design capacity (ministry list, else a published design figure);
  the gauge's own table volume at the full supply level is kept beside it for comparison
Pure standard library, so it runs in GitHub Actions without extra packages.
"""
import json, os, statistics as st
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VG = os.path.join(ROOT, "data", "vgauge")


def dahiti_monthly(lakes, key):
    s = lakes.get(key, {}).get("water-level-altimetry")
    if not s:
        return {}
    by = {}
    for line in s.strip().splitlines()[1:]:
        t, wse, u = line.split(";")
        if float(u) >= 0.3:
            continue
        by.setdefault(t[:7], []).append(float(wse))
    return {m: st.median(v) for m, v in by.items()}


def round_geom(g, nd=4):
    def r(c):
        return [round(c[0], nd), round(c[1], nd)] if isinstance(c[0], (int, float)) else [r(x) for x in c]
    if g["type"] == "GeometryCollection":
        gs = [round_geom(x, nd) for x in g["geometries"] if x["type"] in ("Polygon", "MultiPolygon")]
        return gs[0] if len(gs) == 1 else {"type": "GeometryCollection", "geometries": gs}
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


def main():
    cfg = json.load(open(os.path.join(VG, "reservoirs.json")))["reservoirs"]
    try:
        lakes = json.load(open(os.path.join(ROOT, "data", "dahiti_lakes.json")))["lakes"]
    except FileNotFoundError:
        lakes = {}
    out = []
    for r in cfg:
        p = os.path.join(VG, r["key"] + ".json")
        if not os.path.exists(p):
            continue
        g = json.load(open(p))
        a = g["aev"]; h0 = a["h0"]; A = a["area_km2"]; V = a["vol_mcm"]
        ser = [s for s in g["series"] if "level_area" in s and s["date"] >= r.get("show_from", "1900-01")]
        alt = dahiti_monthly(lakes, r.get("dahiti", r["key"]))
        since = r.get("calib_since", "2000-01")
        diffs = [s["level_area"] - alt[s["date"]] for s in ser if s["date"] in alt and s["date"] >= since]
        off = round(st.median(diffs), 2) if len(diffs) >= 6 else 0.0
        spread = round(st.pstdev(diffs), 2) if len(diffs) >= 6 else None
        fsl = r.get("fsl")
        v_fsl = V[fsl - h0] if fsl and h0 <= fsl < h0 + len(V) else None
        rows = []
        for s in ser:
            lev = s["level_area"] - off
            rows.append([s["date"], round(s["area_km2"], 1), round(lev, 2), round(s["vol_mcm"] / 1000, 3)])
        last = rows[-1] if rows else None
        res = {
            "key": r["key"], "name": r.get("label", r["name"]), "country": r["country"], "river": r.get("river", ""),
            "dam": r.get("dam"), "fsl": fsl, "capacity_bcm": round(r["capacity_mcm"] / 1000, 2) if r.get("capacity_mcm") else None,
            "capacity_source": r.get("capacity_source", ""),
            "table_bcm_at_fsl": round(v_fsl / 1000, 2) if v_fsl else None,
            "offset_m": off, "offset_spread_m": spread, "offset_n": len(diffs), "has_altimetry": bool(alt),
            "pct_full": round(100 * last[3] / (r["capacity_mcm"] / 1000)) if (last and r.get("capacity_mcm")) else None,
            "series": rows,
            "altimetry": sorted([m, round(v, 2)] for m, v in alt.items()),
            "aev": [[h0 + i, round(A[i], 1), round(V[i] / 1000, 3)] for i in range(len(A))],
            "outline": round_geom(g["outline"]),
            "season_since": r.get("season_since", 2017),
            "generated": g.get("generated"),
        }
        out.append(res)
    json.dump({"built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "reservoirs": out},
              open(os.path.join(VG, "summary.json"), "w"), separators=(",", ":"))
    for x in out:
        print(x["key"], "offset", x["offset_m"], "±", x["offset_spread_m"], "n", x["offset_n"], "last", x["series"][-1], "pct", x["pct_full"])


if __name__ == "__main__":
    main()
