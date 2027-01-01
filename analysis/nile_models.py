"""Rain and lake models for the second version of the Nile-to-Nasser balance (phase 2 and 3).

Phase 2 (rain model GR2M, analysis/basin_model.gr2m, rain CHIRPS from nile_rain.json,
potential evaporation TerraClimate from nile_pet.json):
  * Atbara with Tekeze and Setit: sub-basins 9-1..9-5 and 9-7 (9-6 Gash-Mareb does not reach the
    Atbara). One parameter set, fitted so the 1991-2020 mean monthly flow matches the mean monthly
    flow at Kilo 3, GRDC 1664100, 1912-1982 (the same regime the first version scaled).
  * Sobat: upland sub-basins 6-1..6-4 and 6-7 with X1 of the Abay calibration (1135 mm) and X2 fitted
    so their natural flow matches the sub-basins file (ENTRO/SP1999 figures). The plains and Machar
    marshes are a linear reservoir (my pick: k = 1.5 months) with a loss factor fitted so the mean at
    the mouth is 13.0 bcm a year (mean Sobat discharge 412 m3/s).
  * Dinder (8-14) and Rahad (8-15): X1 1135 mm, X2 fitted to 2.8 and 1.1 bcm a year (sub-basins file).

Phase 3 (White Nile):
  * Lake Victoria outflow from the G-REALM 10-day level (EGM2008) and the Agreed Curve
    Q = 66.3 (H - 7.96)^2.01 m3/s, H on the Jinja gauge. The gauge offset is set so that May 2020
    equals the recorded 13.42 m (Lake Victoria Basin Commission). Assumes releases follow the curve.
  * Kyoga and Albert local inflows: their long-term natural flows from the sub-basins file (0.69 and
    4.0 bcm a year), spread evenly (no levels for these lakes: their storage change is left out).
  * Torrents between Nimule and Mongalla (4-1..4-4): GR2M, X1 1135 mm, X2 fitted to 3.5 bcm a year.
  * Sudd: annual outflow = a * inflow^b on a 12-month moving inflow, b = 0.6 (my pick: the Sudd
    outflow varies much less than its inflow), a fitted so the 1993-2020 mean passes 46.1% of the
    inflow (the Bahr el Jebel transfer factor in the sub-basins file).
  * Bahr el Ghazal: constant 0.29 bcm a year (sub-basins file).
  * White Nile at Malakal = Sudd outflow + Bahr el Ghazal + Sobat mouth.
Output: data/basin/nile_models.json. Changes no existing file.
"""
import json
import math
import os
import re
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "analysis"))
from basin_model import gr2m  # noqa: E402

B = os.path.join(ROOT, "data", "basin")
DAYS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
KILO3 = np.array([7.5, 2.9, 0.3, 1.4, 2.9, 28.4, 596.5, 2002.7, 1291.0, 289.1, 61.1, 19.0]) * DAYS * 86400 / 1e9
X1_ABAY = 1135.0


def load():
    R = json.load(open(os.path.join(B, "nile_rain.json")))
    E = json.load(open(os.path.join(B, "nile_pet.json")))
    rz = {z["id"]: z for z in R["zones"]}
    ei = {m: i for i, m in enumerate(E["months"])}
    ez = {}
    for z in E["zones"]:   # line evaporation up with the rain months; months it lacks use its mean of the same month
        clim = {}
        for m, v in zip(E["months"], z["pet_mm"]):
            if v is not None:
                clim.setdefault(m[5:], []).append(v)
        clim = {k: sum(v) / len(v) for k, v in clim.items()}
        pet = []
        for m in R["months"]:
            v = z["pet_mm"][ei[m]] if m in ei else None
            pet.append(clim.get(m[5:]) if v is None else v)
        ez[z["id"]] = dict(z, pet_mm=pet)
    G = json.load(open(os.path.join(ROOT, "data", "endisi", "map", "nile_subbasins.geojson")))
    lt = {}
    for f in G["features"]:
        info = " ".join(f["properties"]["info"])
        zid = f["properties"]["name"].split(" ")[0]
        m = re.search(r"التدفق الخارج الطبيعي: ([\d.]+)", info)
        lt[zid] = float(m.group(1)) if m else 0.0
    return R["months"], rz, ez, lt


def zone_q(rz, ez, zid, x1, x2):
    P = np.array(rz[zid]["rain_mm"], float)
    Ev = np.array(ez[zid]["pet_mm"], float)
    return gr2m(np.nan_to_num(P), np.nan_to_num(Ev), x1, x2) * rz[zid]["area_km2"] / 1e6   # bcm a month


def fit_x2(rz, ez, zones, target, idx, x1=X1_ABAY):
    best = None
    for x2 in np.linspace(0.1, 2.5, 241):
        q = sum(zone_q(rz, ez, z, x1, x2) for z in zones)
        ann = q[idx].sum() / (len(idx) / 12)
        if best is None or abs(ann - target) < best[0]:
            best = (abs(ann - target), x2, ann)
    return best[1], best[2]


def linres(q, k):
    """Linear reservoir, k in months."""
    out, s = np.zeros_like(q), 0.0
    c = 1 - math.exp(-1 / k)
    for i, v in enumerate(q):
        s += v
        o = s * c
        s -= o
        out[i] = o
    return out


# Off: the MODIS open-water area (sudd_area.json) misses flooded papyrus and grass, so it is a few
# thousand km2 where the Sudd floods tens of thousands, and its jumps make the balance worse
# (tested 2027-01-01: Lake Nasser check mean 78.5, spread 13.4, against 76.5 and 9.4 without it).
# Sentinel-1 radar area (sudd_area_s1.json, sees flooded vegetation) tested 2027-01-02: mean 79.7, spread 11.0: also worse.
# Turn on once a flooded-area series that includes flooded vegetation is available.
USE_SUDD_AREA = False
CAL_FROM = "2015"      # first year of the Sentinel-1 flooded area; k is fitted on CAL_FROM-2020


def area_series(months):
    """Flooded area (km2) per month for 4-5 and 6-6 from sudd_area.json, lined up with the rain months;
    months before MODIS (2000) or after its last month use that zone's mean of the same month."""
    p = os.path.join(B, "sudd_area_s1.json")          # Sentinel-1 radar (2015 on); the MODIS file is not used
    if not USE_SUDD_AREA or not os.path.exists(p):
        return None
    S = json.load(open(p))
    out = {}
    for z in ("4-5", "6-6"):
        d = dict(zip(S["months"], S["zones"][z]["flooded_km2"]))
        clim = {}
        for m, v in d.items():
            if v is not None:
                clim.setdefault(m[5:], []).append(v)
        clim = {k: float(np.mean(v)) for k, v in clim.items()}
        out[z] = np.array([d[m] if d.get(m) is not None else clim.get(m[5:], 0.0) for m in months], float)
    return out


def main():
    months, rz, ez, lt = load()
    n = len(months)
    cal = [i for i, m in enumerate(months) if "1991" <= m[:4] <= "2020"]
    mo = np.array([int(m[5:]) - 1 for m in months])
    out = dict(months=months, notes={}, series={})

    # ---- Atbara / Tekeze / Setit: two parameters, regime fit to Kilo 3
    AZ = ["9-1", "9-2", "9-3", "9-4", "9-5", "9-7"]
    best = None
    for x1 in np.geomspace(100, 3000, 30):
        for x2 in np.linspace(0.3, 1.5, 49):
            q = sum(zone_q(rz, ez, z, x1, x2) for z in AZ)
            clim = np.array([q[[i for i in cal if mo[i] == k]].mean() for k in range(12)])
            err = ((clim - KILO3) ** 2).sum()
            if best is None or err < best[0]:
                best = (err, x1, x2, clim, q)
    _, ax1, ax2, aclim, atb = best
    nse = 1 - ((aclim - KILO3) ** 2).sum() / ((KILO3 - KILO3.mean()) ** 2).sum()
    per = {z: round(float(zone_q(rz, ez, z, ax1, ax2)[cal].sum() / 30), 2) for z in AZ}
    out["notes"]["atbara"] = dict(x1=round(ax1), x2=round(ax2, 3), regime_nse=round(nse, 3),
                                  mean_bcm=round(float(aclim.sum()), 2), target_bcm=round(float(KILO3.sum()), 2),
                                  per_zone_model=per, per_zone_file={z: lt[z] for z in AZ})
    out["series"]["atbara_natural"] = atb
    print("Atbara", out["notes"]["atbara"])

    # ---- Sobat
    SZ = ["6-1", "6-2", "6-3", "6-4", "6-7"]
    tgt = sum(lt[z] for z in SZ)
    sx2 = {z: fit_x2(rz, ez, [z], lt[z], cal)[0] for z in SZ}      # one X2 per sub-basin, fitted to its own long-term flow
    nat = sum(zone_q(rz, ez, z, X1_ABAY, sx2[z]) for z in SZ)
    sann = float(nat[cal].sum() / 30)
    routed = linres(nat, 1.5)
    f = 13.0 / (routed[cal].sum() / 30)
    mouth = routed * f
    SA = area_series(months)
    if SA is not None:
        # Machar marshes and plains: loss = kM * flooded area (6-6) * (potential evaporation - rain)
        net66 = np.clip(np.array(ez["6-6"]["pet_mm"], float) - np.nan_to_num(np.array(rz["6-6"]["rain_mm"], float)), 0, None)
        lossM = SA["6-6"] * net66 / 1e6
        ref = [i for i in cal if months[i] >= CAL_FROM]
        kM = (routed[ref].sum() - 13.0 * len(ref) / 12) / max(lossM[ref].sum(), 1e-9)
        mouth = np.clip(routed - kM * lossM, 0.02 * routed, None)
        out["notes"]["machar_area_k"] = round(float(kM), 3)
    out["notes"]["sobat"] = dict(x1=X1_ABAY, x2={z: round(float(v), 3) for z, v in sx2.items()}, natural_bcm=round(sann, 2), natural_target_bcm=round(tgt, 2),
                                 routing_k_months=1.5, pass_factor=round(f, 3), mouth_bcm=13.0,
                                 per_zone_model={z: round(float(zone_q(rz, ez, z, X1_ABAY, sx2[z])[cal].sum() / 30), 2) for z in SZ},
                                 per_zone_file={z: lt[z] for z in SZ})
    out["series"]["sobat_natural"] = nat
    out["series"]["sobat_mouth"] = mouth
    print("Sobat", out["notes"]["sobat"])

    # ---- Dinder and Rahad
    dr = np.zeros(n)
    for z, t in (("8-14", lt.get("8-14", 2.8)), ("8-15", lt.get("8-15", 1.1))):
        x2, ann = fit_x2(rz, ez, [z], t, cal)
        q = zone_q(rz, ez, z, X1_ABAY, x2)
        out["notes"]["dinder" if z == "8-14" else "rahad"] = dict(x1=X1_ABAY, x2=round(x2, 3), mean_bcm=round(ann, 2), target_bcm=t)
        out["series"]["dinder" if z == "8-14" else "rahad"] = q
        dr += q
    out["series"]["dinder_rahad"] = dr
    print("Dinder", out["notes"]["dinder"], "Rahad", out["notes"]["rahad"])

    # ---- Phase 3: Lake Victoria outflow from the Agreed Curve
    L = json.load(open(os.path.join(B, "lake_levels.json")))["lakes"]["victoria"]
    raw = open(os.path.join(B, "lakes_raw", "victoria_%06d.txt" % L["id"])).read().splitlines()
    acc = {}
    for line in raw:
        p = line.split()
        if len(p) >= 15 and re.fullmatch(r"\d{8}", p[2]):
            h = float(p[14])
            if h < 9000:
                acc.setdefault(p[2][:4] + "-" + p[2][4:6], []).append(h)
    vm = {m: float(np.mean(v)) for m, v in acc.items()}
    offset = vm["2020-05"] - 13.42
    H = []
    last = None
    for m in months:
        if m in vm:
            last = vm[m] - offset
        H.append(last)
    H = np.array([np.nan if h is None else h for h in H], float)
    qv = 66.3 * np.clip(H - 7.96, 0, None) ** 2.01            # m3/s
    vic = qv * DAYS[mo] * 86400 / 1e9                          # bcm a month
    out["notes"]["victoria"] = dict(offset_m=round(offset, 2), jinja_mean_1993_2020=round(float(np.nanmean(H[[i for i in cal if months[i] >= "1993"]])), 2),
                                    outflow_mean_1993_2020_bcm=round(float(np.nansum(vic[[i for i in cal if months[i] >= "1993"]]) / 28), 2),
                                    levels_from=min(vm), levels_to=max(vm))
    print("Victoria", out["notes"]["victoria"])

    # Kyoga + Albert local, torrents
    local = np.full(n, (lt.get("2-1", 0) + lt.get("2-2", 0) + lt.get("2-3", 0) + lt.get("3-1", 4.0)) / 12)
    TZ = ["4-1", "4-2", "4-3", "4-4"]
    tx2, tann = fit_x2(rz, ez, TZ, sum(lt[z] for z in TZ), cal)
    tor = sum(zone_q(rz, ez, z, X1_ABAY, tx2) for z in TZ)
    mong = vic + local + tor
    out["notes"]["torrents"] = dict(x1=X1_ABAY, x2=round(tx2, 3), mean_bcm=round(tann, 2))

    # Sudd: out_annual = a * in_annual^b on a 12-month moving inflow (used when no flooded area is available)
    b = 0.6
    ok = ~np.isnan(mong)
    mov = np.array([np.nanmean(mong[max(0, i - 11):i + 1]) * 12 if ok[i] else np.nan for i in range(n)])   # bcm/yr
    ref = [i for i in cal if months[i] >= "1993" and ok[i]]
    mean_in = float(np.nanmean(mov[ref]))
    a = 0.461 * mean_in / mean_in ** b
    sudd = a * mov ** b / 12                                   # bcm a month, smooth
    if SA is not None:
        # Sudd with its measured flooded area: loss = kS * area(4-5) * (potential evaporation - rain); the
        # wetland delays the rest by a linear store of 4 months (my pick). kS fitted so CAL_FROM-2020 passes 46.1%.
        net45 = np.clip(np.array(ez["4-5"]["pet_mm"], float) - np.nan_to_num(np.array(rz["4-5"]["rain_mm"], float)), 0, None)
        lossS = SA["4-5"] * net45 / 1e6
        inflow = np.nan_to_num(mong)
        ref2 = [i for i in cal if months[i] >= CAL_FROM and ok[i]]
        kS = (inflow[ref2].sum() * (1 - 0.461)) / max(lossS[ref2].sum(), 1e-9)
        sudd = linres(np.clip(inflow - kS * lossS, 0.1 * inflow, None), 4.0)
        sudd[~ok] = np.nan
        out["notes"]["sudd_area"] = dict(k=round(float(kS), 3), flooded_mean_km2_cal=round(float(SA["4-5"][ref2].mean())),
                                         flooded_max_km2=round(float(np.nanmax(SA["4-5"]))), store_months=4.0,
                                         outflow_mean_cal_bcm=round(float(np.nanmean(sudd[ref2]) * 12), 2))
        print("Sudd (flooded area)", out["notes"]["sudd_area"])
    beg = np.full(n, 0.29 / 12)
    malakal = sudd + beg + mouth
    out["notes"]["sudd"] = dict(b=b, a=round(a, 3), inflow_mean_1993_2020_bcm=round(mean_in, 2),
                                outflow_mean_1993_2020_bcm=round(float(np.nanmean(sudd[ref]) * 12), 2))
    out["notes"]["malakal_mean_1993_2020_bcm"] = round(float(np.nanmean(malakal[ref]) * 12), 2)
    print("Sudd", out["notes"]["sudd"], "Malakal", out["notes"]["malakal_mean_1993_2020_bcm"])
    for k, v in (("victoria_out", vic), ("kyoga_albert_local", local), ("torrents", tor), ("mongalla", mong),
                 ("sudd_out", sudd), ("bahr_el_ghazal", beg), ("malakal", malakal)):
        out["series"][k] = v

    # yearly table for the check
    yrs = {}
    for i, m in enumerate(months):
        yrs.setdefault(m[:4], []).append(i)
    out["yearly"] = {y: {k: round(float(np.nansum(v[ix])), 2) for k, v in out["series"].items()}
                     for y, ix in yrs.items() if len(ix) == 12}
    out["series"] = {k: [None if (isinstance(x, float) and math.isnan(x)) else round(float(x), 4) for x in v]
                     for k, v in out["series"].items()}
    out["sources"] = dict(
        rain="CHIRPS monthly, data/basin/nile_rain.json", pet="TerraClimate, data/basin/nile_pet.json",
        model="GR2M (Mouelhi et al. 2006), analysis/basin_model.py",
        kilo3="Atbara at Kilo 3, GRDC 1664100, mean monthly 1912-1982",
        subbasins="Nile sub-basins file (natural hydrology): long-term natural flows and transfer factors per sub-basin",
        sobat_mean="Sobat mean discharge 412 m3/s (about 13.0 bcm a year)",
        lake_levels="G-REALM 10-day Lake Victoria levels (NASA GSFC / USDA FAS), EGM2008",
        agreed_curve="Q = 66.3 (H - 7.96)^2.01 m3/s, H on the Jinja gauge; gives about 790 m3/s at 11.4 m, against about 814 on the original curve (Institute of Hydrology 1993)",
        jinja_2020="Lake Victoria at 13.42 m on the Jinja gauge in May 2020 (Lake Victoria Basin Commission)")
    json.dump(out, open(os.path.join(B, "nile_models.json"), "w"), separators=(",", ":"))
    print("wrote nile_models.json")


if __name__ == "__main__":
    main()
