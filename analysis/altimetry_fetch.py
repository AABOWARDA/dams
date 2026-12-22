"""Fetch public altimetry water levels (no account) for Nile-basin reservoirs from NASA GSFC Global Water Monitor
(G-REALM products; public domain; cite NASA and USDA/FAS, https://earth.gsfc.nasa.gov/gwm/lake/Index).

Downloads the bulk tarballs, lists their members to data/altimetry/gwm_members.txt, and extracts the files of the
lake IDs / names below into data/altimetry/gwm/.
"""
import io, os, re, tarfile, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "altimetry")
URLS = ["https://earth.gsfc.nasa.gov/gwm/zip/lake.10.tar.gz", "https://earth.gsfc.nasa.gov/gwm/zip/lake.30.tar.gz",
        "https://earth.gsfc.nasa.gov/gwm/zip/lake.27.tar.gz", "https://earth.gsfc.nasa.gov/gwm/zip/lake.21.tar.gz",
        "https://earth.gsfc.nasa.gov/gwm/zip/lake.35.tar.gz",
        "https://har.gsfc.nasa.gov/pub/danu/power/Reservoir_data/GWM_HEP_reservoirs.tgz"]
IDS = ["100403", "201437", "301437", "101437", "001456", "006165", "001597", "101296", "201296", "301296", "401296",
       "004701", "000404", "000544", "003924"]
NAMES = re.compile(r"Aulia|Roseires|Merowe|Burdana|Tekeze|Millennium|Gibe|Chomen|Koka|Wakena|Sennar|Girba|Fincha|Nasser|Tana", re.I)


def main():
    os.makedirs(os.path.join(OUT, "gwm"), exist_ok=True)
    members = []
    for u in URLS:
        try:
            raw = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "nile-reservoir-monitor"}), timeout=120).read()
        except Exception as e:
            print("failed", u, e); continue
        print("got", u, len(raw), "bytes")
        try:
            tf = tarfile.open(fileobj=io.BytesIO(raw), mode="r:*")
        except Exception as e:
            print("not a tar", u, e); continue
        tag = os.path.basename(u).split(".tar")[0].replace(".tgz", "")
        for m in tf.getmembers():
            members.append(f"{tag}\t{m.name}\t{m.size}")
            base = os.path.basename(m.name)
            if m.isfile() and (any(i in base for i in IDS) or NAMES.search(base)):
                safe = re.sub(r"[^A-Za-z0-9_.\-]", "_", f"{tag}__{base}")
                data = tf.extractfile(m).read()
                if len(data) < 5_000_000:
                    open(os.path.join(OUT, "gwm", safe), "wb").write(data)
                    print("kept", safe, len(data))
    open(os.path.join(OUT, "gwm_members.txt"), "w").write("\n".join(members))
    print(len(members), "members listed")


if __name__ == "__main__":
    main()
