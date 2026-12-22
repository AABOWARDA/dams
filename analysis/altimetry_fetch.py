"""Fetch public altimetry water levels (no account needed) for Nile-basin reservoirs.

Step 1 (this run): G-REALM (USDA-FAS / NASA) list of lakes and reservoirs -> data/altimetry/grealm_list.txt,
and the rows for Sudan, South Sudan, Ethiopia, Egypt -> data/altimetry/grealm_nile.json.
If data/altimetry/request.json names G-REALM files ("grealm_files": [...]), each is downloaded to data/altimetry/grealm/.
"""
import json, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "altimetry")
BASE = "https://ipad.fas.usda.gov/lakes/images/"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "nile-reservoir-monitor (research)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def main():
    os.makedirs(OUT, exist_ok=True)
    txt = get(BASE + "LakesReservoirsCSV.txt")
    open(os.path.join(OUT, "grealm_list.txt"), "w").write(txt)
    rows = [l for l in txt.splitlines() if re.search(r"Sudan|Ethiopia|Egypt", l)]
    json.dump({"source": BASE + "LakesReservoirsCSV.txt", "header": txt.splitlines()[:6], "rows": rows},
              open(os.path.join(OUT, "grealm_nile.json"), "w"), indent=1)
    print(len(rows), "rows for Sudan / South Sudan / Ethiopia / Egypt")
    for l in rows:
        print(l)
    req_p = os.path.join(OUT, "request.json")
    files = json.load(open(req_p)).get("grealm_files", []) if os.path.exists(req_p) else []
    os.makedirs(os.path.join(OUT, "grealm"), exist_ok=True)
    for f in files:
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", f):
            continue
        try:
            open(os.path.join(OUT, "grealm", f), "w").write(get(BASE + f))
            print("got", f)
        except Exception as e:
            print("failed", f, e)


if __name__ == "__main__":
    main()
