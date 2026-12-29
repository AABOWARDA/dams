"""Monthly CHIRPS rain (mm) for each of the 57 Nile sub-basins in data/endisi/map/nile_subbasins.geojson.

No Earth Engine: takes CHIRPS v2.0 monthly rain from the IRI/LDEO Climate Data Library (a box around the
Nile, 0.05 degree, five years per request; the CHC server refuses GitHub runners) and averages each
sub-basin (cell areas weighted by cos(latitude)).
Writes data/basin/nile_rain.json. Months already in that file are not downloaded again.

Run: python analysis/nile_rain.py [first_year]
"""
import concurrent.futures as cf
import gzip
import io
import json
import math
import os
import sys
import time
import urllib.request
from datetime import date

import numpy as np
import rasterio
import rasterio.transform
from rasterio import features

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "basin", "nile_rain.json")
SUB = os.path.join(ROOT, "data", "endisi", "map", "nile_subbasins.geojson")
BASE = "https://data.chc.ucsb.edu/products/CHIRPS-2.0/africa_monthly/tifs/chirps-v2.0.{y}.{m:02d}.tif"
BBOX = (21.0, -5.0, 41.5, 32.0)   # lon/lat box around the Nile basin


IRI = ("https://iridl.ldeo.columbia.edu/SOURCES/.UCSB/.CHIRPS/.v2p0/.monthly/.global/.precipitation/"
       "X/{x0}/{x1}/RANGEEDGES/Y/{y0}/{y1}/RANGEEDGES/T/(Jan%20{a})/(Dec%20{b})/RANGEEDGES/data.nc")
MDAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def fetch_years(a, b):
    url = IRI.format(x0=BBOX[0], x1=BBOX[2], y0=BBOX[1], y1=BBOX[3], a=a, b=b)
    for k in range(4):
        try:
            with urllib.request.urlopen(url, timeout=900) as r:
                return r.read()
        except Exception as e:
            print("retry", a, b, e, flush=True)
            time.sleep(20 * (k + 1))
    return None


def main():
    first = int(sys.argv[1]) if len(sys.argv) > 1 else 1991
    g = json.load(open(SUB))
    old = json.load(open(OUT)) if os.path.exists(OUT) else None
    have = {}
    if old:
        for z in old["zones"]:
            for m, v in zip(old["months"], z["rain_mm"]):
                if v is not None:
                    have.setdefault(m, {})[z["id"]] = v
    today = date.today()
    want = []
    for y in range(first, today.year + 1):
        for m in range(1, 13):
            if (y, m) >= (today.year, today.month):
                break
            key = f"{y}-{m:02d}"
            if key not in have:
                want.append((y, m))
    print(len(want), "months to download,", len(have), "already in the file")

    import netCDF4
    ids = [f["properties"]["name"].split(" ")[0] for f in g["features"]]
    vals = {}

    def save():
        for mm, row in vals.items():
            have[mm] = dict(zip(ids, row))
        months = sorted(have)
        zones = []
        for f, zid in zip(g["features"], ids):
            p = f["properties"]
            area = next((x for x in p.get("info", []) if x.startswith("المساحة")), "")
            zones.append(dict(id=zid, name=p["name"], major=p["major"], color=p.get("color"),
                              area_km2=float(area.split(":")[1].replace("كم2", "").replace(",", "").strip()) if area else None,
                              rain_mm=[have[mm].get(zid) for mm in months]))
        tmp = OUT + ".tmp"
        json.dump(dict(generated=date.today().isoformat(),
                       source="CHIRPS v2.0 monthly (Climate Hazards Center, UCSB) via the IRI/LDEO Climate Data Library, mean over each sub-basin",
                       months=months, zones=zones), open(tmp, "w"), ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, OUT)
        return months

    masks = None
    years = sorted({y for y, m in want}, reverse=True)
    chunks = []
    while years:
        top = years[0]
        grp = [y for y in years if y > top - 5]
        chunks.append((min(grp), max(grp)))
        years = [y for y in years if y <= top - 5]
    wanted = {f"{y}-{m:02d}" for y, m in want}
    masked = None
    for a, b in chunks:
        t0 = time.time()
        data = fetch_years(a, b)
        if data is None:
            print("could not get", a, b, flush=True)
            continue
        ds = netCDF4.Dataset("chirps.nc", memory=data)
        var = ds.variables["precipitation"]
        units = getattr(var, "units", "")
        X, Y, T = ds.variables["X"][:], ds.variables["Y"][:], ds.variables["T"][:]
        if masks is None:
            dx, dy = float(X[1] - X[0]), float(Y[1] - Y[0])
            tr = rasterio.transform.Affine(dx, 0, float(X[0]) - dx / 2, 0, dy, float(Y[0]) - dy / 2)
            h, w = len(Y), len(X)
            wgt = np.repeat(np.cos(np.radians(np.asarray(Y, dtype=float)))[:, None], w, axis=1)
            masks = []
            for f in g["features"]:
                mk = features.geometry_mask([f["geometry"]], out_shape=(h, w), transform=tr, invert=True)
                if mk.sum() == 0:
                    mk = features.geometry_mask([f["geometry"]], out_shape=(h, w), transform=tr, invert=True, all_touched=True)
                masks.append((mk, wgt[mk]))
            print("grid", h, w, "units", units, flush=True)
        for k, t in enumerate(T):
            mi = int(np.floor(float(t)))
            key = f"{1960 + mi // 12}-{mi % 12 + 1:02d}"
            if key not in wanted:
                continue
            arr = np.ma.filled(var[k, :, :].astype("float64"), np.nan)
            arr[arr < 0] = np.nan
            if "day" in units:
                arr = arr * MDAYS[mi % 12]
            row = []
            for mk, wv in masks:
                v = arr[mk]
                ok = ~np.isnan(v)
                row.append(round(float((v[ok] * wv[ok]).sum() / wv[ok].sum()), 1) if ok.any() else None)
            vals[key] = row
        ds.close()
        save()
        print(a, b, "done in", round(time.time() - t0), "s", len(vals), "months so far", flush=True)

    if masks is None and not have:
        sys.exit("no CHIRPS file could be downloaded")
    months = save()
    print("wrote", OUT, len(months), "months", months[0], "to", months[-1])


if __name__ == "__main__":
    main()
