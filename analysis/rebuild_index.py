"""Rebuild data/endisi/sites_index.json from every data/endisi/<group>/sites/sites.json (newest first)."""
import glob, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "endisi")
p = os.path.join(DATA, "sites_index.json")
old = {g["group"]: g for g in (json.load(open(p))["groups"] if os.path.exists(p) else [])}
groups = []
for f in glob.glob(os.path.join(DATA, "*", "sites", "sites.json")):
    s = json.load(open(f))
    g = s["group"]
    groups.append({"group": g, "label": s.get("label") or old.get(g, {}).get("label", g),
                   "sites": len(s["sites"]), "comp": s["comp"], "generated": s.get("generated", "")})
groups.sort(key=lambda g: g["generated"], reverse=True)
json.dump({"groups": groups}, open(p, "w"), ensure_ascii=False, indent=1)
print(len(groups), "groups")
