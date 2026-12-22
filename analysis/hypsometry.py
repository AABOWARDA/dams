"""Storage change without an elevation model: altimetry levels + satellite water areas (hypsometry method).

For a reservoir with public Sentinel-3 altimetry (NASA GSFC Global Water Monitor / G-REALM files in data/altimetry/gwm):
1. pair each altimetry level with the water area seen within 4 days by Sentinel-1 radar (cover >= 80 %),
   else with the Sentinel-2 / Dynamic World area of the same month;
2. fit a level-area curve that only rises (isotonic regression), drop pairs far from it, smooth it on 15 knots;
3. storage above the smallest area seen = integral of area over level along that curve (trapezoids);
4. each month's area -> level and storage change on the curve.
Quality: "good" when the level-from-area error is at most 15 % of the level range seen, else "poor"
(e.g. a shallow, vegetated reservoir whose area scatters at the same level).
This gives storage changes (and their rates) but not the water below the lowest level seen
(Schwatke et al. 2020, doi:10.3390/rs12101606, use the same idea).
"""
import os
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GWM = os.path.join(ROOT, "data", "altimetry", "gwm")


def read_gwm(fn):
    """[(date 'YYYY-MM-DD', height m EGM2008)] from one GWM lake file; drops fills and errors >= 0.5 m."""
    out = []
    for line in open(os.path.join(GWM, fn)):
        p = line.split()
        if len(p) >= 16 and p[2].isdigit() and len(p[2]) == 8:
            try:
                h, e = float(p[14]), float(p[6])
            except ValueError:
                continue
            if h < 9000 and e < 0.5:
                out.append((f"{p[2][:4]}-{p[2][4:6]}-{p[2][6:]}", h))
    return out


def pava(y):
    v, w, idx = list(map(float, y)), [1.0] * len(y), [[i] for i in range(len(y))]
    i = 0
    while i < len(v) - 1:
        if v[i] > v[i + 1]:
            nw = w[i] + w[i + 1]
            v[i] = (v[i] * w[i] + v[i + 1] * w[i + 1]) / nw; w[i] = nw; idx[i] += idx[i + 1]
            del v[i + 1], w[i + 1], idx[i + 1]
            i = max(i - 1, 0)
        else:
            i += 1
    out = np.empty(len(y))
    for val, ii in zip(v, idx):
        out[ii] = val
    return out


def _date(s):
    return np.datetime64(s[:10] if len(s) >= 10 else s + "-15")


def pairs(alt, s1_days, opt_months):
    """alt [(date, h)], s1_days [(date, area)], opt_months {YYYY-MM: area} -> arrays A, h, src."""
    s1d = np.array([_date(d) for d, _ in s1_days]) if s1_days else np.array([], dtype="datetime64[D]")
    s1a = np.array([a for _, a in s1_days], float)
    A, H, S = [], [], []
    for d, h in alt:
        t = _date(d)
        if len(s1d):
            m = np.abs((s1d - t).astype(int)) <= 4
            if m.any():
                A.append(float(np.median(s1a[m]))); H.append(h); S.append("radar"); continue
        a = opt_months.get(d[:7])
        if a:
            A.append(a); H.append(h); S.append("optical")
    return np.array(A), np.array(H), S


def fit(A, H):
    o = np.argsort(A); A, H = A[o], H[o]
    h1 = pava(H); r = H - h1
    mad = 1.4826 * np.median(np.abs(r)) + 0.2
    keep = np.abs(r) < 4 * mad
    A, H = A[keep], H[keep]
    hq = pava(H)
    sm = np.array([np.median(hq[max(0, i - 2): i + 3]) for i in range(len(hq))])
    Ak = np.quantile(A, np.linspace(0, 1, 15))
    hk = np.maximum.accumulate(np.interp(Ak, A, sm))
    Ak, ix = np.unique(Ak, return_index=True); hk = hk[ix]
    err = H - np.interp(A, Ak, hk)
    Vk = np.concatenate([[0], np.cumsum((Ak[1:] + Ak[:-1]) / 2 * np.diff(hk))]) / 1000   # bcm above the smallest area
    return Ak, hk, Vk, int(keep.sum()), float(np.sqrt(np.mean(err ** 2)))


def storage_change(files, s1_days, opt_months, months):
    """files: GWM file names; months [(YYYY-MM, area_radar_or_None, area_optical_or_None)] -> dict for the summary."""
    alt = sorted(x for f in files if os.path.exists(os.path.join(GWM, f)) for x in read_gwm(f))
    if len(alt) < 12:
        return None
    A, H, S = pairs(alt, s1_days, opt_months)
    if len(A) < 12:
        return None
    Ak, hk, Vk, n, rmse = fit(A, H)
    rows = []
    for m, ar, ao in months:
        a = ar if ar else ao
        if not a:
            continue
        a = min(max(a, Ak[0]), Ak[-1])              # stay inside the range the curve has seen
        rows.append([m, round(float(np.interp(a, Ak, hk)), 2), round(float(np.interp(a, Ak, Vk)), 3), "radar" if ar else "optical"])
    span = float(hk[-1] - hk[0])
    quality = "good" if span > 0 and rmse / span <= 0.15 else "poor"   # scatter small against the level range seen
    return {"quality": quality, "level_span_m": round(span, 2), "curve": {"area_km2": [round(float(x), 1) for x in Ak], "level_m": [round(float(x), 2) for x in hk],
                      "storage_above_min_bcm": [round(float(x), 3) for x in Vk]},
            "pairs": n, "level_rmse_m": round(rmse, 2), "altimetry": [[d, round(h, 2)] for d, h in alt],
            "series": rows, "source": "Sentinel-3 altimetry from NASA GSFC Global Water Monitor (G-REALM, NASA and USDA/FAS)"}
