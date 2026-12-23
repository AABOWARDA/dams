"""Natural (no-dam) monthly flow at the Abay nodes, from rain and potential evaporation.

Model: GR2M (Mouelhi et al. 2006), one parameter set for every sub-basin, run per
sub-basin and summed down the node tree. PROVISIONAL calibration: the two parameters are
fitted so that the mean monthly flow at GERD over 1981-2010 matches the mean monthly
flow of the Blue Nile at Roseires 1912-1982 (GRDC 1663800, via the UNH/GRDC Composite
Runoff Fields site). That is a regime match, not a time-series fit; it will be replaced by
a fit to gauged flows when those are available.

Also: GERD water balance with the satellite storage series (release = inflow - net
evaporation - storage change) and inflow scenarios (dry / median / wet years).
Output: data/basin/abay_flow.json
"""
import json, os, math
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, "data", "basin")
V = os.path.join(ROOT, "data", "vgauge")

# Blue Nile at Roseires, mean monthly discharge 1912-1982, m3/s (GRDC 1663800)
ROSEIRES = [330.7, 240.3, 183.7, 154.6, 235.5, 627.6, 2462.1, 5703.4, 4664.8, 2436.1, 1004.3, 538.0]
DAYS = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
REF = np.array(ROSEIRES) * np.array(DAYS) * 86400 / 1e9   # bcm per month
SRC_REF = "Blue Nile at Roseires, mean monthly discharge 1912-1982 (GRDC 1663800, UNH/GRDC Composite Runoff Fields)"


def gr2m(P, E, x1, x2, S0=0.5, R0=0.3):
    S, R = S0 * x1, R0 * 60.0
    Q = np.zeros(len(P))
    for i, (p, e) in enumerate(zip(P, E)):
        phi = math.tanh(p / x1)
        S1 = (S + x1 * phi) / (1 + phi * S / x1)
        P1 = p + S - S1
        psi = math.tanh(e / x1)
        S2 = S1 * (1 - psi) / (1 + psi * (1 - S1 / x1))
        S = S2 / (1 + (S2 / x1) ** 3) ** (1 / 3)
        P2 = S2 - S
        R1 = R + P1 + P2
        R2 = x2 * R1
        q = R2 * R2 / (R2 + 60.0)
        R = R2 - q
        Q[i] = q
    return Q   # mm per month


def run(F, x1, x2):
    """mm per month per zone -> bcm per month at each node (sum of zones upstream)."""
    zq = {}
    for z in F["zones"]:
        P = np.array(z["rain_mm"], float); E = np.array(z["pet_mm"], float)
        zq[z["key"]] = gr2m(P, E, x1, x2) * z["zone_area_km2"] / 1e6   # bcm
    node = {}
    kids = {}
    for z in F["zones"]:
        if z["down"]:
            kids.setdefault(z["down"], []).append(z["key"])

    def total(k):
        if k not in node:
            node[k] = zq[k] + sum((total(c) for c in kids.get(k, [])), np.zeros_like(zq[k]))
        return node[k]
    for z in F["zones"]:
        total(z["key"])
    return node


def main():
    F = json.load(open(os.path.join(B, "abay_forcing.json")))
    months = F["months"]
    cal = [i for i, m in enumerate(months) if "1981" <= m[:4] <= "2010"]
    best = None
    for x1 in np.geomspace(100, 3000, 36):
        for x2 in np.linspace(0.3, 1.2, 37):
            q = run(F, x1, x2)["gerd"]
            clim = np.array([q[[i for i in cal if int(months[i][5:]) == mo]].mean() for mo in range(1, 13)])
            err = ((clim - REF) ** 2).sum()
            if best is None or err < best[0]:
                best = (err, x1, x2, clim)
    _, x1, x2, clim = best
    nse = 1 - ((clim - REF) ** 2).sum() / ((REF - REF.mean()) ** 2).sum()
    print(f"GR2M x1={x1:.0f} mm, x2={x2:.3f}; regime NSE {nse:.3f}; mean annual {clim.sum():.1f} vs {REF.sum():.1f} bcm")
    nodes = run(F, x1, x2)

    # yearly totals at GERD and scenario years (complete years only)
    years = sorted({m[:4] for m in months if months.count(m[:4] + "-12") or True})
    yr_tot = {}
    for y in years:
        idx = [i for i, m in enumerate(months) if m[:4] == y]
        if len(idx) == 12:
            yr_tot[y] = float(nodes["gerd"][idx].sum())
    vals = np.array(list(yr_tot.values()))
    pick = {}
    for name, p in (("dry", 10), ("median", 50), ("wet", 90)):
        target = np.percentile(vals, p)
        y = min(yr_tot, key=lambda k: abs(yr_tot[k] - target))
        pick[name] = dict(year=y, bcm=round(yr_tot[y], 1), percentile=p)
    # driest run of 5 consecutive years
    ys = sorted(yr_tot)
    runs = [(sum(yr_tot[ys[i + k]] for k in range(5)) / 5, ys[i]) for i in range(len(ys) - 4)]
    low5 = min(runs)
    pick["dry5"] = dict(start=low5[1], mean_bcm=round(low5[0], 1))

    # GERD water balance with satellite storage (monthly storage from the virtual gauge)
    S = {r["key"]: r for r in json.load(open(os.path.join(V, "summary.json")))["reservoirs"]}
    g = S.get("gerd", {})
    rows = g.get("rows") or g.get("series") or []
    stor = {}
    for r in rows:
        if isinstance(r, list) and len(r) >= 4 and r[3] is not None:
            stor[r[0]] = (r[3], r[1])      # month -> (bcm, area km2)
    gz = next(z for z in F["zones"] if z["key"] == "gerd")
    bal = []
    for i, m in enumerate(months):
        if i == 0 or m not in stor or months[i - 1] not in stor:
            continue
        dS = stor[m][0] - stor[months[i - 1]][0]
        area = stor[m][1] or 0
        net_evap = max(gz["pet_mm"][i] - gz["rain_mm"][i], 0) * area / 1e6
        inflow = float(nodes["gerd"][i])
        bal.append([m, round(inflow, 3), round(net_evap, 3), round(dS, 3), round(inflow - net_evap - dS, 3)])

    out = dict(generated=F["generated"], months=months, model="GR2M monthly, one parameter set for all sub-basins",
               params=dict(x1_mm=round(float(x1)), x2=round(float(x2), 3)),
               calibration=dict(status="provisional", target=SRC_REF, period="1981-2010 model vs 1912-1982 gauge regime",
                                regime_nse=round(float(nse), 3), model_mean_annual_bcm=round(float(clim.sum()), 1),
                                gauge_mean_annual_bcm=round(float(REF.sum()), 1),
                                model_regime_bcm=[round(float(v), 2) for v in clim], gauge_regime_bcm=[round(float(v), 2) for v in REF]),
               nodes=[dict(key=z["key"], name=z["name"], kind=z["kind"], lat=z["lat"], lon=z["lon"], down=z["down"],
                           up_area_km2=z["up_area_km2"], flow_bcm=[round(float(v), 3) for v in nodes[z["key"]]])
                      for z in F["zones"]],
               gerd_yearly_bcm={k: round(v, 1) for k, v in yr_tot.items()}, scenario_years=pick,
               gerd_balance=dict(columns=["month", "inflow_bcm", "net_evap_bcm", "storage_change_bcm", "release_bcm"], rows=bal),
               sources=F["sources"])
    json.dump(out, open(os.path.join(B, "abay_flow.json"), "w"), separators=(",", ":"))
    print("scenario years:", pick)
    print("balance months:", len(bal))


if __name__ == "__main__":
    main()
