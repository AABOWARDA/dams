"""Build data/vgauge/summary.json for the Lakes & reservoirs tab from the per-reservoir gauge files.

For each reservoir in data/vgauge/reservoirs.json that has a gauge file:
- monthly series: water area, level from area (raw), level shifted to the altimetry datum, storage
- calibration: where DAHITI altimetry (data/dahiti_lakes.json) overlaps, the level is shifted by the
  median difference (gauge - altimetry) over the overlap; storage is not changed (it comes from area)
- percent full: storage / design capacity (ministry list, else a published design figure);
  the gauge's own table volume at the full supply level is kept beside it for comparison
Pure standard library, so it runs in GitHub Actions without extra packages.
"""
import json, os, sys, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hypsometry import storage_change
from datetime import date, timedelta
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


def s1_clean(days, off, win=22, tol=4.0):
    """Radar days with a level: shift by the optical offset, drop days > tol m from the median of +-win days."""
    pts = sorted((d["date"], d["level_area"] - off) for d in days if d.get("level_area") is not None and d.get("cover", 0) >= 0.8)
    out = []
    for i, (d, v) in enumerate(pts):
        t = date.fromisoformat(d)
        near = [w for e, w in pts if abs((date.fromisoformat(e) - t).days) <= win]
        if len(near) >= 3 and abs(v - st.median(near)) > tol:
            continue
        out.append((d, v))
    return out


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
    out, skipped = [], []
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
        # radar: own offset to the altimetry datum (else to the optical levels), then monthly median
        s1 = s1_clean(g.get("s1", []), off)
        s1_month = {}
        for d, v in s1:
            if d[:7] >= r.get("show_from", "1900-01"):
                s1_month.setdefault(d[:7], []).append(v)
        s1_month = {m: st.median(v) for m, v in s1_month.items()}
        ref = {m: a for m, a in alt.items() if m >= since} if len(diffs) >= 6 else {s["date"]: s["level_area"] - off for s in ser}
        d1 = [s1_month[m] - ref[m] for m in s1_month if m in ref]
        off1 = round(st.median(d1), 2) if len(d1) >= 6 else 0.0
        s1_month = {m: v - off1 for m, v in s1_month.items()}
        opt = {s["date"]: (s["level_area"] - off, s["area_km2"]) for s in ser}

        def vol_at(lev):   # table volume at a level on the page's datum
            x = lev + off - h0; k = int(x // 1); f = x - k
            if k < 0 or k + 1 >= len(V):
                return None
            return (V[k] + f * (V[k + 1] - V[k])) / 1000, A[k] + f * (A[k + 1] - A[k])
        rows = []
        for m in sorted(set(opt) | set(s1_month)):
            vs = [x for x in (opt.get(m, (None,))[0], s1_month.get(m)) if x is not None]
            lev = sum(vs) / len(vs)
            va = vol_at(lev)
            if not va:
                continue
            src = "both" if (m in opt and m in s1_month) else ("optical" if m in opt else "radar")
            rows.append([m, round(va[1], 1), round(lev, 2), round(va[0], 3), src])
        # reservoirs filled before Feb 2000: SRTM shows the lake surface, so the table starts there (a jump in area)
        floor = None
        if r.get("built") and r["built"] < 2000 and len(A) > 2:
            jumps = [A[i + 1] - A[i] for i in range(len(A) - 1)]
            i = max(range(len(jumps)), key=lambda k: jumps[k])
            if jumps[i] > 0.15 * A[-1]:
                floor = h0 + i + 1 - off
                for x in rows:
                    if x[2] <= floor + 0.5:
                        x[2] = None; x[3] = None
        rows = [x for x in rows if x[2] is not None] + [x for x in rows if x[2] is None]
        rows.sort(key=lambda x: x[0])
        known = [x for x in rows if x[2] is not None]
        last = known[-1] if known else None
        res = {
            "key": r["key"], "name": r.get("label", r["name"]), "country": r["country"], "river": r.get("river", ""),
            "dam": r.get("dam"), "fsl": fsl, "capacity_bcm": round(r["capacity_mcm"] / 1000, 2) if r.get("capacity_mcm") else None,
            "capacity_source": r.get("capacity_source", ""),
            "table_bcm_at_fsl": round(v_fsl / 1000, 2) if v_fsl else None,
            "offset_m": off, "offset_spread_m": spread, "offset_n": len(diffs), "has_altimetry": bool(alt),
            "pct_full": round(100 * last[3] / (r["capacity_mcm"] / 1000)) if (last and r.get("capacity_mcm") and floor is None) else None,
            "built": r.get("built"), "table_floor_m": round(floor, 1) if floor is not None else None,
            "series": rows,
            "check": (lambda e: {"n": len(e), "bias_m": round(st.mean(e), 2), "spread_m": round(st.pstdev(e), 2)} if len(e) >= 6 else None)(
                [x[2] - alt[x[0]] for x in rows if x[2] is not None and x[0] in alt and x[0] >= since]),
            "radar_days": [[d, round(v - off1, 2)] for d, v in s1 if d[:7] >= r.get("show_from", "1900-01")],
            "radar_offset_m": off1,
            "optical_months": [[m, round(v[0], 2)] for m, v in sorted(opt.items())],
            "altimetry": sorted([m, round(v, 2)] for m, v in alt.items()),
            "aev": [[h0 + i, round(A[i], 1), round(V[i] / 1000, 3)] for i in range(len(A))],
            "outline": round_geom(g["outline"]),
            "season_since": r.get("season_since", 2017),
            "generated": g.get("generated"),
        }
        # storage change from altimetry + water area, where public Sentinel-3 levels exist (no elevation model needed)
        hy = None
        if r.get("gwm"):
            s1d = [(d["date"], d["area_km2"]) for d in g.get("s1", []) if d.get("cover", 0) >= 0.8 and d.get("area_km2")]
            optm = {x["date"]: x["area_km2"] for x in g["series"] if x.get("area_km2")}
            rmon = {}
            for d, a in s1d:
                rmon.setdefault(d[:7], []).append(a)
            mons = sorted(set(optm) | set(rmon))
            mons = [m for m in mons if m >= r.get("show_from", "1900-01")]
            hy = storage_change(r["gwm"], s1d, optm, [(m, st.median(rmon[m]) if m in rmon else None, optm.get(m)) for m in mons])
        res["hyps"] = hy
        if len(known) < 12 and not hy:   # too few months above the table's floor: show it as waiting for another method
            skipped.append({"key": r["key"], "name": res["name"], "country": r["country"], "river": res["river"], "built": r.get("built"),
                            "reason": "the lake stayed below the water level the elevation model saw in 2000; needs altimetry or a survey table"})
            continue
        out.append(res)
    json.dump({"built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "reservoirs": out, "not_shown": skipped},
              open(os.path.join(VG, "summary.json"), "w"), separators=(",", ":"))
    for x in out:
        print(x["key"], "offset", x["offset_m"], "radar offset", x["radar_offset_m"], "months", len(x["series"]), "radar days", len(x["radar_days"]), "last", x["series"][-1], "pct", x["pct_full"])


if __name__ == "__main__":
    main()
