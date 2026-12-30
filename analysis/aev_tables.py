"""Level -> area -> volume tables for the level-to-volume calculator: data/vgauge/aev.json.

Reservoirs: the elevation-model tables in data/vgauge/summary.json (Lakes tab). Lake Nasser: the
level-volume relation of Elba, Farghaly & Urban (2014), WL = 96.332 V^0.126 (V in bcm).
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = json.load(open(os.path.join(ROOT, "data", "vgauge", "summary.json")))
# reservoirs that already held water when the elevation model (SRTM, 2000) was made:
# their tables give only the water above that surface, not the dead storage below it
PRE2000 = {"roseires": "1966", "sennar": "1925", "jebel_aulia": "1937", "fincha": "1973"}
out = []
for r in S["reservoirs"]:
    a = r.get("aev") or []
    if len(a) < 5:
        continue
    cap = r.get("capacity_bcm")
    rows, top = [], max(x[2] for x in a)
    k0 = max(0, next(i for i, x in enumerate(a) if x[2] > 0) - 1)
    for x in a[k0:]:
        rows.append([x[0], round(x[1], 2), round(x[2], 4)])
        # stop a little above full storage, or where the area stops growing
        if cap and x[2] > 1.5 * cap:
            break
    last = r["series"][-1] if r.get("series") else None
    out.append(dict(
        key=r["key"], name=r["name"], country=r.get("country"), capacity_bcm=cap, capacity_source=r.get("capacity_source"),
        rows=rows, partial=r["key"] in PRE2000, built_before_dem=PRE2000.get(r["key"]),
        latest=dict(month=last[0], level=last[2], area=last[1], volume=last[3]) if last else None,
        source="Elevation model (SRTM/Copernicus DEM) of the reservoir basin, as in the Lakes tab"))
rows = []
wl = 140.0
while wl <= 183.0 + 1e-9:
    rows.append([round(wl, 1), None, round((wl / 96.332) ** (1 / 0.126), 3)])
    wl += 0.5
out.append(dict(key="nasser", name="Lake Nasser (High Aswan Dam)", country="Egypt / Sudan", capacity_bcm=162.0,
                capacity_source="High Aswan Dam design storage at 182 m", rows=rows, partial=False,
                source="Elba, Farghaly & Urban (2014), Int. J. Geosciences 5:156-169: WL = 96.332 V^0.126"))
json.dump(dict(reservoirs=out), open(os.path.join(ROOT, "data", "vgauge", "aev.json"), "w"), separators=(",", ":"))
print([(x["key"], len(x["rows"]), x["rows"][0][0], x["rows"][-1][0]) for x in out])
