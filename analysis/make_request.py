"""
Build ENDISI run requests from the workflow inputs (or the schedule).

  python analysis/make_request.py plan --event EVENT --river RIVER
      prints a JSON list of rivers, one job each
  python analysis/make_request.py make --event EVENT --river RIVER --scope main|all
      [--base-start --base-end --comp-start --comp-end --thr] --out FILE
      writes one request file

Empty periods = the last 12 full months (comparison) and the 12 months before (baseline).
"""
import argparse, datetime as dt, json, os, re, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "endisi")
EN = {"Blue Nile": "Blue Nile (Abay)", "Tekeze": "Tekeze", "Gash": "Gash (Mareb)"}
AR = {"Blue Nile": "أباي (النيل الأزرق)", "Tekeze": "تكزي", "Didessa": "ديدسا", "Dabus": "دابوس", "Dindar": "الدندر",
      "Shinfa": "شنفا", "Angereb": "أنجريب", "Atbara": "عطبرة", "Gash": "القاش (مأرب)", "Guder": "جودر", "Muger": "موجر",
      "Jamma": "جيما", "Birr": "بير", "Gumara": "قمارا", "Reb": "ريب", "Lesser Abay": "أباي الصغير", "Kusa": "كوسا",
      "Hanger": "هانجر", "Galegu": "جاليجو", "Gandua": "جاندوا", "Goangh": "جوانج", "Casa": "كاسا", "Giba": "جيبا"}


def rivers():
    return sorted(json.load(open(os.path.join(DATA, "river_tiles.json"))))


def last_years(today=None):
    t = today or dt.date.today()
    comp_end = t.replace(day=1) - dt.timedelta(days=1)
    comp_start = dt.date(comp_end.year - 1, comp_end.month, 1) + dt.timedelta(days=32)
    comp_start = comp_start.replace(day=1)
    base_end = comp_start - dt.timedelta(days=1)
    base_start = dt.date(comp_start.year - 1, comp_start.month, 1)
    return [base_start.isoformat(), base_end.isoformat()], [comp_start.isoformat(), comp_end.isoformat()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "make"])
    ap.add_argument("--event", default="workflow_dispatch")
    ap.add_argument("--river", default="")
    ap.add_argument("--scope", default="")
    ap.add_argument("--base-start", default=""); ap.add_argument("--base-end", default="")
    ap.add_argument("--comp-start", default=""); ap.add_argument("--comp-end", default="")
    ap.add_argument("--thr", default="")
    ap.add_argument("--out", default="/tmp/request.json")
    a = ap.parse_args()

    if a.cmd == "plan":
        if a.event == "push":
            req = json.load(open(os.path.join(DATA, "request.json")))
            if req.get("reindex"):
                out = ["__skip__"]
            elif "batch" in req:
                out = [f"__batch__:{b['river']}|{b.get('scope', 'all')}" for b in req["batch"]]
            else:
                out = ["__file__:" + g["group"] for g in req["groups"]] if "groups" in req else ["__file__"]
        elif a.event == "schedule" or a.river in ("", "ALL"):
            out = rivers()
        else:
            out = [a.river]
        print(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        return

    if a.river.startswith("__file__"):
        req = json.load(open(os.path.join(DATA, "request.json")))
        if ":" in a.river:  # one group of a sites-only batch
            g = a.river.split(":", 1)[1]
            req = dict(req, **next(x for x in req["groups"] if x["group"] == g))
            req.pop("groups", None)
        json.dump(req, open(a.out, "w"), ensure_ascii=False, indent=1)
        print(req.get("group"))
        return
    if a.river.startswith("__batch__:"):
        a.river, a.scope = a.river.split(":", 1)[1].split("|")
    scope = a.scope or ("all" if a.event == "schedule" else "main")
    base, comp = last_years()
    if a.base_start and a.base_end:
        base = [a.base_start, a.base_end]
    if a.comp_start and a.comp_end:
        comp = [a.comp_start, a.comp_end]
    for d in base + comp:
        dt.date.fromisoformat(d)  # fails loudly on a bad date
    thr = float(a.thr) if a.thr.strip() else 0.0
    tiles = json.load(open(os.path.join(DATA, "river_tiles.json")))[a.river][scope]
    slug = re.sub(r"[^A-Za-z0-9]+", "_", a.river).strip("_")
    group = f"{slug}_{scope}_{base[0][:7]}_{comp[1][:7]}" + ("" if thr == 0 else f"_t{thr:g}")
    label = f"{EN.get(a.river, a.river)} – {'main stem' if scope == 'main' else 'with tributaries'} – {base[0][:7]} vs {comp[1][:7]}"
    req = {"group": group, "label": label, "river": a.river, "scope": scope, "tiles": tiles,
           "base": base, "comp": comp, "thr": thr, "dmin": 0.15, "min_area_m2": 5000, "mask": "SCL", "chips": 0}
    json.dump(req, open(a.out, "w"), ensure_ascii=False, indent=1)
    print(f"{group}: {len(tiles)} tiles, {base} vs {comp}, thr {thr}")


if __name__ == "__main__":
    main()
