"""How many Sentinel images does each free STAC source hold around two proposed dams (last 90 days)?"""
import json, datetime as dt, os, traceback
import pystac_client, planetary_computer

PTS = {"p04": (37.83, 9.90), "p27": (37.81, 11.76)}   # replaced below from dams.json
dams = {d["id"]: d for d in json.load(open("data/watch/dams.json"))["dams"]}
today = dt.date.today(); t0 = today - dt.timedelta(days=90)
win = f"{t0}/{today}"
out = {"date": str(today), "window": win, "dams": {}}
pc = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=planetary_computer.sign_inplace)
es = pystac_client.Client.open("https://earth-search.aws.element84.com/v1")
for k in ("p04", "p27"):
    d = dams[k]; bbox = [d["lon"] - 0.05, d["lat"] - 0.05, d["lon"] + 0.05, d["lat"] + 0.05]
    r = {"name": d["name"]}
    for label, cli, coll in (("pc_s2", pc, "sentinel-2-l2a"), ("pc_s1rtc", pc, "sentinel-1-rtc"),
                             ("es_s2", es, "sentinel-2-l2a"), ("pc_worldcover", pc, "esa-worldcover")):
        try:
            its = list(cli.search(collections=[coll], bbox=bbox, datetime=win if label != "pc_worldcover" else None).items())
            dates = sorted({i.datetime.date().isoformat() for i in its if i.datetime})
            r[label] = {"items": len(its), "days": len(dates), "last": dates[-1] if dates else None,
                        "assets": sorted(its[0].assets)[:30] if its else []}
            if label == "pc_s2" and its:   # can we read a pixel window?
                import rasterio
                with rasterio.open(its[0].assets["B04"].href) as src:
                    r[label]["read_ok"] = src.width > 0
        except Exception as e:
            r[label] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    out["dams"][k] = r
    print(k, json.dumps(r)[:600], flush=True)
json.dump(out, open("data/watch_pc/probe.json", "w"), indent=1)
