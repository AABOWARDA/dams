"""10-day water levels of Lakes Victoria, Kyoga and Albert from G-REALM (NASA/USDA global water
monitor, public, no account): https://earth.gsfc.nasa.gov/gwm/lake/
Finds each lake's product by the name in the file header, keeps the raw text, and writes
data/basin/lake_levels.json with monthly mean levels. Changes no existing file.
"""
import json
import os
import re
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://earth.gsfc.nasa.gov/gwm/timeseries/lake{:06d}.10d.2.txt"
WANT = {"victoria": "victoria", "kyoga": "kyoga", "albert": "albert"}
IDS = [314] + list(range(290, 360))


def get(u):
    req = urllib.request.Request(u, headers={"User-Agent": "nile-rivers-monitor (GitHub Actions)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("latin-1")


def parse(txt):
    """Rows of the 10-day product: date (YYYYMMDD) and height (m). Finds the columns by pattern."""
    rows = []
    for line in txt.splitlines():
        p = line.split()
        if len(p) < 4 or not re.fullmatch(r"\d{8}", p[2] if len(p) > 2 else ""):
            continue
        try:
            d = p[2]
            h = float(p[3])
        except ValueError:
            continue
        if abs(h) < 900:
            rows.append((d, h))
    return rows


def main():
    found, seen = {}, set()
    for i in IDS:
        if i in seen:
            continue
        seen.add(i)
        try:
            txt = get(URL.format(i))
        except Exception as e:
            print(i, "no file", str(e)[:80], flush=True)
            continue
        head = " ".join(txt.splitlines()[:40]).lower()
        name = next((k for k, w in WANT.items() if w in head), None)
        print(i, name or "-", txt.splitlines()[0][:100] if txt else "", flush=True)
        if name and name not in found:
            found[name] = (i, txt)
        if len(found) == len(WANT):
            break
        time.sleep(0.3)
    out = {"source": "G-REALM 10-day products (NASA GSFC / USDA FAS), https://earth.gsfc.nasa.gov/gwm/lake/",
           "generated": time.strftime("%Y-%m-%d"), "lakes": {}}
    os.makedirs(os.path.join(ROOT, "data", "basin", "lakes_raw"), exist_ok=True)
    for name, (i, txt) in found.items():
        open(os.path.join(ROOT, "data", "basin", "lakes_raw", f"{name}_{i:06d}.txt"), "w").write(txt)
        rows = parse(txt)
        mon = {}
        for d, h in rows:
            mon.setdefault(d[:4] + "-" + d[4:6], []).append(h)
        out["lakes"][name] = dict(id=i, header=txt.splitlines()[:40], n=len(rows),
                                  monthly={m: round(sum(v) / len(v), 3) for m, v in sorted(mon.items())})
        print(name, i, "rows", len(rows), "months", len(mon), flush=True)
    json.dump(out, open(os.path.join(ROOT, "data", "basin", "lake_levels.json"), "w"), indent=0)


if __name__ == "__main__":
    main()
