"""SECOND VERSION (phase 2 and 3) of the Nile-to-Nasser monthly balance. The first version,
analysis/nile_cascade.py and data/basin/nile_cascade.json, is left as it is.

What changes from the first version (the rest is the same, described below):
  * Atbara with Tekeze and Setit: GR2M rain model of its own sub-basins (nile_models.json), in place
    of the Kilo 3 regime scaled by the Blue Nile's wetness.
  * Dinder + Rahad: GR2M rain model of their two sub-basins, in place of 7% of the Blue Nile.
  * White Nile at Khartoum: modelled White Nile at Malakal (Lake Victoria outflow from satellite
    levels, Sudd, Sobat rain model, Bahr el Ghazal) minus Jebel Aulia and the Malakal-Khartoum reach
    (WN_LOSS, 2.0 bcm a year, my pick guided by Woods 2021: Jebel Aulia and Roseires evaporate
    2.04 bcm a year together) and minus Sudan's White Nile withdrawals; in place of the Mogren regime
    1973-1982, which already had that era's White Nile withdrawals taken out.
  * Sudan's withdrawals stay 13.8 bcm a year, now split 60% Blue Nile, 15% White Nile, 25% main Nile
    (my pick from the irrigated areas: White Nile schemes and Kenana are about a tenth of the
    cropped area, with sugar cane using more water per hectare). The total is unchanged.

Monthly water balance of the Nile from GERD down to the inflow of Lake Nasser (phase 1).

Writes data/basin/nile_cascade.json. It does not change any existing file.

What is measured or modelled, and what is estimated:
  * Blue Nile at the Sudan border: GERD release from the GERD balance in abay_flow.json
    (satellite storage + rain model). Before GERD storage began (Aug 2020): the rain model's
    natural flow at GERD, which is calibrated to the Roseires regime.
  * Storage change of Roseires, Sennar, Khashm el Girba, Upper Atbara & Setit, Tekeze and
    Merowe: satellite water area + level-area-volume relation (data/vgauge, tab 2 / lakes tab).
  * Dinder + Rahad: 7 % of the Blue Nile flow (Hassaballah et al. 2017, HESS 21:5217),
    taken as 7 % of the modelled natural Blue Nile of the same month.
  * Atbara (with Tekeze and Setit): GRDC 1664100 Kilo 3 mean monthly regime 1912-1982,
    scaled each month by how wet the Blue Nile model is against its 1981-2010 normal.
  * White Nile at Khartoum: GRDC 1673100 Mogren mean monthly regime 1973-1982 (already
    after Jebel Aulia's evaporation and operation).
  * Khartoum -> Dongola channel losses and routing: GRDC regimes, Dongola (1662100) minus
    Khartoum (1663100) + Mogren + Kilo 3.
  * Sudan's withdrawals: 13.8 bcm/yr (Woods 2021, MIT thesis: mean of the most recent decade),
    spread over the months by an assumed irrigation calendar.
  * Reservoir evaporation: satellite water area x an assumed open-water rate.
"""
import heapq
import json
import math
import os
from datetime import date, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, "data", "basin")
V = os.path.join(ROOT, "data", "vgauge")
DAYS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
TO_BCM = DAYS * 86400 / 1e9


def regime(q):
    return np.array(q) * TO_BCM


# GRDC mean monthly discharge (m3/s) from the UNH/GRDC Composite Runoff Fields station pages
GRDC = {
    "roseires": ("Blue Nile at Roseires Dam, GRDC 1663800, 1912-1982",
                 [330.7, 240.3, 183.7, 154.6, 235.5, 627.6, 2462.1, 5703.4, 4664.8, 2436.1, 1004.3, 538.0]),
    "khartoum": ("Blue Nile at Khartoum, GRDC 1663100, 1900-1982",
                 [255.3, 175.6, 145.4, 148.0, 178.2, 413.7, 1932.5, 5757.2, 5128.3, 2684.8, 899.0, 435.6]),
    "kilo3": ("Atbara at Kilo 3, GRDC 1664100, 1912-1982",
              [7.5, 2.9, 0.3, 1.4, 2.9, 28.4, 596.5, 2002.7, 1291.0, 289.1, 61.1, 19.0]),
    "mogren": ("White Nile at Mogren (Khartoum), GRDC 1673100, 1973-1982",
               [1010.8, 776.3, 793.3, 1160.6, 1045.7, 763.4, 569.1, 535.0, 844.4, 1120.1, 1065.2, 1083.3]),
    "dongola": ("Main Nile at Dongola, GRDC 1662100, 1912-1984",
                [1285.8, 1006.0, 831.3, 881.7, 828.7, 845.3, 1930.4, 6984.0, 7866.5, 4895.2, 2510.9, 1596.9]),
}
REG = {k: regime(v[1]) for k, v in GRDC.items()}

DR_SHARE = 0.07
W_SPLIT = {"blue_nile": 0.60, "white_nile": 0.15, "main_nile": 0.25}
WN_LOSS = 2.0
WITHDRAW_BCM = 13.8
WITHDRAW_RANGE = [12.0, 17.8]
# share of the year's withdrawals in each month (assumed irrigation calendar: summer crops Jul-Nov,
# winter wheat Dec-Mar, little in Apr-Jun)
WITHDRAW_SHAPE = [0.10, 0.09, 0.07, 0.04, 0.03, 0.04, 0.08, 0.11, 0.12, 0.12, 0.11, 0.09]
# assumed open-water evaporation, mm per day (annual mean; a seasonal shape is applied)
EVAP = {"roseires": 5.0, "sennar": 5.5, "khashm": 6.0, "atbara_setit": 6.0, "tekeze": 4.5, "merowe": 6.0}
EVAP_SHAPE = np.array([0.80, 0.90, 1.05, 1.15, 1.20, 1.15, 1.00, 0.95, 1.00, 1.00, 0.95, 0.85])
EVAP_SHAPE = EVAP_SHAPE / EVAP_SHAPE.mean()

DAMS = {  # key: (name, river, lat, lon, built)
    "roseires": ("Roseires", "Blue Nile", 11.799, 34.388, "1966, raised 2013"),
    "sennar": ("Sennar", "Blue Nile", 13.549, 33.618, "1925"),
    "khashm": ("Khashm el Girba", "Atbara", 14.925, 35.906, "1964"),
    "atbara_setit": ("Upper Atbara & Setit", "Atbara / Setit", 14.27, 36.17, "2017"),
    "tekeze": ("Tekeze (TK-5)", "Tekeze", 13.3468, 38.7436, "2009"),
    "merowe": ("Merowe", "Main Nile", 18.668, 32.05, "2009"),
}

NODES = [  # key, name, lat, lon, what
    ("gerd", "GERD release", 11.2157, 35.0936, "dam"),
    ("border", "Blue Nile at the Sudan border (El Diem)", 11.24, 34.98, "flow"),
    ("roseires", "Roseires", 11.799, 34.388, "dam"),
    ("sennar", "Sennar", 13.549, 33.618, "dam"),
    ("dr", "Dinder & Rahad join", 14.40, 33.52, "trib"),
    ("khartoum_bn", "Blue Nile at Khartoum", 15.60, 32.56, "flow"),
    ("mogren", "White Nile at Khartoum (Mogren)", 15.55, 32.48, "flow"),
    ("tekeze", "Tekeze (TK-5)", 13.3468, 38.7436, "dam"),
    ("atbara_setit", "Upper Atbara & Setit", 14.27, 36.17, "dam"),
    ("khashm", "Khashm el Girba", 14.925, 35.906, "dam"),
    ("atbara_mouth", "Atbara joins the Nile", 17.68, 33.98, "flow"),
    ("tamaniat", "Main Nile below Khartoum", 16.05, 32.57, "flow"),
    ("merowe", "Merowe", 18.668, 32.05, "dam"),
    ("dongola", "Inflow to Lake Nasser (at Dongola)", 19.17, 30.48, "flow"),
]


def month_list(a, b):
    out, y, m = [], int(a[:4]), int(a[5:])
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def storage(key):
    """Monthly (area km2, volume bcm) from the virtual-gauge files."""
    if key == "khashm":
        d = json.load(open(os.path.join(V, "khashm.json")))
        return {r["date"]: (r.get("area_km2"), (r["vol_mcm"] / 1000) if r.get("vol_mcm") is not None else None)
                for r in d["series"]}
    S = json.load(open(os.path.join(V, "summary.json")))
    r = next(x for x in S["reservoirs"] if x["key"] == key)
    return {row[0]: (row[1], row[3]) for row in r["series"]}


def smooth(series):
    """3-month centred mean of the volume, to damp month-to-month noise of the satellite volumes."""
    ms = sorted(series)
    out = {}
    for i, m in enumerate(ms):
        vals = [series[x][1] for x in ms[max(0, i - 1):i + 2] if series[x][1] is not None]
        out[m] = (series[m][0], float(np.mean(vals)) if vals and series[m][1] is not None else None)
    return out


def nasser():
    """Lake Nasser monthly mean storage (bcm) from DAHITI levels and Elba et al. (2014) WL = 96.332 V^0.126."""
    d = json.load(open(os.path.join(ROOT, "data", "dahiti_lakes.json")))
    txt = d["lakes"]["nasser"]["water-level-altimetry"]
    acc = {}
    for line in txt.strip().splitlines()[1:]:
        t, wse, _ = line.split(";")
        acc.setdefault(t[:7], []).append(float(wse))
    out = {}
    for m, v in acc.items():
        wl = float(np.mean(v))
        out[m] = (round(wl, 2), round((wl / 96.332) ** (1 / 0.126), 2))
    return out


# ---------- river lines from the Nile network ----------
def build_graph():
    g = json.load(open(os.path.join(ROOT, "data", "endisi", "map", "nile_rivers.geojson")))
    key = lambda p: (round(p[0], 4), round(p[1], 4))
    adj, pts = {}, {}
    def link(a, b):
        d = math.hypot(a[0] - b[0], a[1] - b[1])
        adj.setdefault(a, []).append((b, d))
        adj.setdefault(b, []).append((a, d))
    ends = []
    for f in g["features"]:
        line = [key(p) for p in f["geometry"]["coordinates"]]
        for p in line:
            pts[p] = p
        for a, b in zip(line, line[1:]):
            link(a, b)
        ends += [line[0], line[-1]]
    # join line ends that touch other lines within ~2 km
    allp = list(pts)
    arr = np.array(allp)
    for e in ends:
        d = np.hypot(arr[:, 0] - e[0], arr[:, 1] - e[1])
        for i in np.where((d > 0) & (d < 0.02))[0]:
            link(e, allp[i])
    return adj, arr, allp


def route(G, a, b):
    adj, arr, allp = G
    near = lambda p: allp[int(np.argmin(np.hypot(arr[:, 0] - p[1], arr[:, 1] - p[0])))]
    s, t = near(a), near(b)
    dist, prev, q = {s: 0}, {}, [(0, s)]
    while q:
        d, u = heapq.heappop(q)
        if u == t:
            break
        if d > dist.get(u, 1e9):
            continue
        for v, w in adj.get(u, []):
            nd = d + w
            if nd < dist.get(v, 1e9):
                dist[v], prev[v] = nd, u
                heapq.heappush(q, (nd, v))
    if t not in dist:
        return None
    path, u = [t], t
    while u != s:
        u = prev[u]
        path.append(u)
    path.reverse()
    return [[round(p[1], 3), round(p[0], 3)] for p in path]   # [lat, lon]


def main():
    M = json.load(open(os.path.join(B, "abay_flow.json")))
    mons = M["months"]
    gerd = next(n for n in M["nodes"] if n["key"] == "gerd")
    nat = dict(zip(mons, gerd["flow_bcm"]))
    cal = [i for i, m in enumerate(mons) if "1981" <= m[:4] <= "2010"]
    clim = np.array([np.mean([gerd["flow_bcm"][i] for i in cal if int(mons[i][5:]) == mo]) for mo in range(1, 13)])
    bal = {r[0]: r for r in M["gerd_balance"]["rows"]}   # month, inflow, evap, dS, release

    months = month_list("2017-01", mons[-1])
    raw = {k: storage(k) for k in DAMS}
    st = {k: smooth(raw[k]) for k in DAMS}
    NS = nasser()
    MD = json.load(open(os.path.join(B, "nile_models.json")))
    MI = {m: i for i, m in enumerate(MD["months"])}

    def mdl(k, m, fallback):
        v = MD["series"][k][MI[m]] if m in MI else None
        return fallback if v is None else v

    def dS(key, m, prev):
        a, b = st[key].get(prev), st[key].get(m)
        if not a or not b or a[1] is None or b[1] is None:
            return 0.0, False
        return b[1] - a[1], True

    rows = []
    for i, m in enumerate(months):
        mo = int(m[5:]) - 1
        prev = months[i - 1] if i else None
        wet = nat[m] / clim[mo] if clim[mo] > 0 else 1.0
        wet_c = min(max(wet, 0.3), 2.5)
        if m in bal:
            border, gerd_dS, gerd_ev = bal[m][4], bal[m][3], bal[m][2]
        else:
            border, gerd_dS, gerd_ev = nat[m], 0.0, 0.0
        dr = mdl("dinder_rahad", m, DR_SHARE * nat[m])
        atb_nat = mdl("atbara_natural", m, REG["kilo3"][mo] * wet_c)
        chan = REG["dongola"][mo] - (REG["khartoum"][mo] + REG["mogren"][mo] + REG["kilo3"][mo])
        ds, ev, ok = {}, {}, {}
        for k in DAMS:
            ds[k], ok[k] = dS(k, m, prev) if prev else (0.0, False)
            a = st[k].get(m)
            area = a[0] if a and a[0] else 0.0
            ev[k] = area * 1e6 * EVAP[k] / 1000 * EVAP_SHAPE[mo] * DAYS[mo] / 1e9
        w = WITHDRAW_BCM * WITHDRAW_SHAPE[mo]
        w_bn, w_wn, w_main = W_SPLIT["blue_nile"] * w, W_SPLIT["white_nile"] * w, W_SPLIT["main_nile"] * w
        mal = mdl("malakal", m, None) if PHASE3 else None
        wn_loss = WN_LOSS * EVAP_SHAPE[mo] * DAYS[mo] / 365.25
        if mal is None:   # phase 2 only: White Nile as in the first version, withdrawals as in the first version
            w_bn, w_wn, w_main = 0.75 * w, 0.0, 0.25 * w
            wn_nat = wn = REG["mogren"][mo]
        else:
            wn_nat = mal - wn_loss
            wn = max(wn_nat - w_wn, 0.05)
        kh_bn = border + dr - ds["roseires"] - ds["sennar"] - ev["roseires"] - ev["sennar"] - w_bn
        atb = atb_nat - ds["tekeze"] - ds["atbara_setit"] - ds["khashm"] - ev["tekeze"] - ev["atbara_setit"] - ev["khashm"]
        flags = []
        if kh_bn < 0.05:
            flags.append("khartoum_bn"); kh_bn = 0.05
        if atb < 0:
            flags.append("atbara_mouth"); atb = 0.0
        tam = kh_bn + wn
        mer_in = tam + atb
        don = mer_in - ds["merowe"] - ev["merowe"] + chan - w_main
        if don < 0.3:
            flags.append("dongola"); don = 0.3
        nat_sum = nat[m] + dr + atb_nat + wn_nat
        rows.append(dict(
            month=m, wet=round(wet, 2), natural_bn=round(nat[m], 3), border=round(border, 3),
            gerd_dS=round(gerd_dS, 3), gerd_evap=round(gerd_ev, 3),
            dinder_rahad=round(dr, 3), atbara_natural=round(atb_nat, 3), white_nile=round(wn, 3),
            malakal=None if mal is None else round(mal, 3), wn_loss=round(wn_loss, 3), withdraw_wn=round(w_wn, 3),
            sobat=mdl("sobat_mouth", m, None), sudd_out=mdl("sudd_out", m, None), victoria_out=mdl("victoria_out", m, None),
            dS={k: round(v, 3) for k, v in ds.items()}, dS_ok={k: ok[k] for k in DAMS},
            evap={k: round(v, 3) for k, v in ev.items()},
            vol={k: (round(raw[k][m][1], 2) if raw[k].get(m) and raw[k][m][1] is not None else None) for k in DAMS},
            withdraw=round(w, 3), channel=round(chan, 3),
            khartoum_bn=round(kh_bn, 3), atbara_mouth=round(atb, 3), tamaniat=round(tam, 3),
            merowe_in=round(mer_in, 3), dongola=round(don, 3), natural_total=round(nat_sum, 3),
            nasser_wl=NS.get(m, (None, None))[0], nasser_bcm=NS.get(m, (None, None))[1], flags=flags))

    # normal year: rain-model normal for the Blue Nile, GRDC regimes, mean withdrawals, no storage change,
    # evaporation at each reservoir's mean 2017-2026 area for that month, no GERD
    normal = []
    for mo in range(12):
        ev = 0.0
        for k in DAMS:
            areas = [st[k][m][0] for m in months if int(m[5:]) - 1 == mo and st[k].get(m) and st[k][m][0]]
            ev += (np.mean(areas) if areas else 0) * 1e6 * EVAP[k] / 1000 * EVAP_SHAPE[mo] * DAYS[mo] / 1e9
        cm = lambda k: float(np.mean([MD["series"][k][i] for i, mm in enumerate(MD["months"]) if "1993" <= mm[:4] <= "2020" and int(mm[5:]) - 1 == mo and MD["series"][k][i] is not None]))
        wn_n = (cm("malakal") - WN_LOSS * EVAP_SHAPE[mo] * DAYS[mo] / 365.25) if PHASE3 else REG["mogren"][mo]
        nt = clim[mo] + cm("dinder_rahad") + cm("atbara_natural") + wn_n
        chan = REG["dongola"][mo] - (REG["khartoum"][mo] + REG["mogren"][mo] + REG["kilo3"][mo])
        normal.append(dict(natural_total=round(nt, 3), dongola=round(nt - ev - WITHDRAW_BCM * WITHDRAW_SHAPE[mo] + chan, 3)))

    G = build_graph()
    pairs = {
        "bn": [(11.2157, 35.0936), (11.799, 34.388), (13.549, 33.618), (15.60, 32.56)],
        "wn": [(13.17, 32.66), (15.239, 32.493), (15.60, 32.50)],
        "main1": [(15.62, 32.53), (17.68, 33.98)],
        "main2": [(17.68, 33.98), (18.668, 32.05), (19.17, 30.48)],
        "main3": [(19.17, 30.48), (21.8, 31.33)],
        "atb": [(13.3468, 38.7436), (14.27, 36.17), (14.925, 35.906), (17.68, 33.98)],
    }
    lines = {}
    for k, pts in pairs.items():
        seg = []
        for a, b in zip(pts, pts[1:]):
            r = route(G, a, b)
            if r is None or len(r) < 2:
                r = [list(a), list(b)]
            seg += r if not seg else r[1:]
        lines[k] = seg

    out = dict(
        generated=date.today().isoformat(), months=months, rows=rows, normal=normal,
        nodes=[dict(key=k, name=n, lat=la, lon=lo, kind=w) for k, n, la, lo, w in NODES],
        dams={k: dict(name=v[0], river=v[1], lat=v[2], lon=v[3], built=v[4], evap_mm_day=EVAP[k], abs_ok=k in ("tekeze", "merowe")) for k, v in DAMS.items()},
        lines=lines,
        assumptions=dict(dinder_rahad_share=DR_SHARE, withdraw_bcm=WITHDRAW_BCM, withdraw_range=WITHDRAW_RANGE,
                         withdraw_shape=WITHDRAW_SHAPE, withdraw_blue_nile_share=W_SPLIT["blue_nile"], withdraw_split=W_SPLIT,
                         white_nile_loss_bcm=WN_LOSS, models=MD["notes"],
                         evap_mm_day=EVAP, wet_index_clip=[0.3, 2.5]),
        grdc={k: dict(label=v[0], bcm=[round(x, 3) for x in REG[k]], year_bcm=round(float(REG[k].sum()), 1)) for k, v in GRDC.items()},
        sources=dict(
            grdc="UNH/GRDC Composite Runoff Fields, station pages (mean monthly discharge)",
            dinder_rahad="Hassaballah et al. (2017) HESS 21:5217-5242, doi:10.5194/hess-21-5217-2017: Dinder and Rahad give about 7% of the Blue Nile's annual flow",
            withdrawals="Woods (2021) MIT thesis, Estimating Sudan Nile Water Withdrawals During the 20th Century Using a Water Balance Approach: 13.83 +/- 0.69 bcm/yr, recent decade; Khalifa, Woods & Eltahir (2023) J. Hydrology 625:129858, doi:10.1016/j.jhydrol.2023.129858: 16.0-17.8 bcm/yr in 2011-2020",
            merowe_evap_check="Published figure of about 1.5 bcm/yr evaporation from Merowe reservoir (NASA/over-view.com)",
            nasser="DAHITI water level; storage from Elba, Farghaly & Urban (2014) Int. J. Geosciences 5:156-169",
            storage="Virtual gauges (Sentinel-2 / Sentinel-1 water area + level-area-volume relation), as in the Lakes tab",
            blue_nile="GR2M rain model (CHIRPS + TerraClimate) and GERD balance, as in the Basin tab",
            version2=MD["sources"]),
    )
    out["version"] = 2
    out["phase3_white_nile"] = PHASE3
    if not PHASE3:
        out["assumptions"]["withdraw_split"] = {"blue_nile": 0.75, "white_nile": 0.0, "main_nile": 0.25}
        out["assumptions"]["withdraw_blue_nile_share"] = 0.75
    path = os.path.join(B, "nile_cascade_v2_wn.json" if PHASE3 else "nile_cascade_v2.json")
    json.dump(out, open(path, "w"), separators=(",", ":"))
    yr = {}
    for r in rows:
        y = r["month"][:4]
        yr.setdefault(y, [0, 0, 0])
        yr[y][0] += r["dongola"]; yr[y][1] += r["natural_total"]; yr[y][2] += 1
    for y, (d, n, c) in yr.items():
        print(y, c, "months  inflow to Nasser", round(d, 1), " natural sum", round(n, 1))
    print("normal year inflow", round(sum(x["dongola"] for x in normal), 1), "natural", round(sum(x["natural_total"] for x in normal), 1))
    print({k: len(v) for k, v in lines.items()})


PHASE3 = False
if __name__ == "__main__":
    # nile_cascade_v2.json: phase 2 (Atbara, Dinder-Rahad from the rain model; White Nile as before).
    # nile_cascade_v2_wn.json: phase 2 + the experimental White Nile from lake levels, Sudd and Sobat.
    main()
    PHASE3 = True
    main()
