"""Monthly CHIRPS rain (mm) for each of the 57 Nile sub-basins in data/endisi/map/nile_subbasins.geojson.

No Earth Engine: downloads the CHIRPS-2.0 Africa monthly GeoTIFFs from the Climate Hazards Center
(data.chc.ucsb.edu, public domain) and averages each sub-basin (cell areas weighted by cos(latitude)).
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
from rasterio import features, windows

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "basin", "nile_rain.json")
SUB = os.path.join(ROOT, "data", "endisi", "map", "nile_subbasins.geojson")
BASE = "https://data.chc.ucsb.edu/products/CHIRPS-2.0/africa_monthly/tifs/chirps-v2.0.{y}.{m:02d}.tif"
BBOX = (21.0, -5.0, 41.5, 32.0)   # lon/lat box around the Nile basin


def fetch(y, m):
    for url in (BASE.format(y=y, m=m) + ".gz", BASE.format(y=y, m=m)):
        for k in range(4):
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    b = r.read()
                return gzip.decompress(b) if url.endswith(".gz") else b
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    break
                time.sleep(3 * (k + 1))
            except Exception:
                time.sleep(3 * (k + 1))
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

    masks, grid = None, None
    vals = {}

    def setup(data):
        nonlocal masks, grid
        with rasterio.MemoryFile(data) as mf, mf.open() as ds:
            win = windows.from_bounds(*BBOX, transform=ds.transform).round_offsets().round_lengths()
            tr = ds.window_transform(win)
            h, w = int(win.height), int(win.width)
            lat = np.array([tr.f + tr.e * (i + 0.5) for i in range(h)])
            wgt = np.repeat(np.cos(np.radians(lat))[:, None], w, axis=1)
            masks = []
            for i, f in enumerate(g["features"]):
                mk = features.geometry_mask([f["geometry"]], out_shape=(h, w), transform=tr, invert=True, all_touched=False)
                if mk.sum() == 0:
                    mk = features.geometry_mask([f["geometry"]], out_shape=(h, w), transform=tr, invert=True, all_touched=True)
                masks.append((mk, wgt[mk]))
            grid = win

    def reduce(data):
        with rasterio.MemoryFile(data) as mf, mf.open() as ds:
            a = ds.read(1, window=grid).astype("float64")
            nd = ds.nodata
        if nd is not None:
            a[a == nd] = np.nan
        a[a < 0] = np.nan
        out = []
        for mk, wv in masks:
            v = a[mk]
            ok = ~np.isnan(v)
            out.append(round(float((v[ok] * wv[ok]).sum() / wv[ok].sum()), 1) if ok.any() else None)
        return out

    ids = [f["properties"]["name"].split(" ")[0] for f in g["features"]]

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
        json.dump(dict(generated=date.today().isoformat(), source="CHIRPS-2.0 Africa monthly (Climate Hazards Center, UCSB), mean over each sub-basin",
                       months=months, zones=zones), open(tmp, "w"), ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, OUT)
        return months

    done = 0
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(fetch, y, m): (y, m) for (y, m) in sorted(want, reverse=True)}
        for fu in cf.as_completed(futs):
            y, m = futs[fu]
            data = fu.result()
            if data is None:
                print("missing", y, m)
                continue
            if masks is None:
                setup(data)
            vals[f"{y}-{m:02d}"] = reduce(data)
            done += 1
            if done % 25 == 0:
                print(done, "done", round(time.time() - t0), "s", flush=True)
                save()

    if masks is None and not have:
        sys.exit("no CHIRPS file could be downloaded")
    months = save()
    print("wrote", OUT, len(months), "months", months[0], "to", months[-1])


if __name__ == "__main__":
    main()
