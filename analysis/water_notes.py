"""Add reviews of new-water sites, sent from the dams page as a GitHub issue, to data/water/notes.json.

Run by .github/workflows/water-notes.yml when an issue titled "[water-notes] ..." is opened by the
repository owner, a member or a collaborator. The issue body holds a ```json {"notes": [...]} ``` block.
Every field is checked; anything malformed is skipped. A note replaces an earlier one for the same scan and site.
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "data", "water", "notes.json")
VERDICTS = {"New reservoir or dam", "Farm pond or small reservoir", "Mine, quarry or tailings water", "Flooded or irrigated land",
            "River or channel change", "Cloud, shadow or false alarm", "Needs a field check"}


def text(v, n):
    return v.strip()[:n] if isinstance(v, str) else ""


def clean(n, issue, login):
    try:
        lat, lon, area = float(n["lat"]), float(n["lon"]), float(n.get("area_ha") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    if not (-5 <= lat <= 25 and 20 <= lon <= 50) or n.get("verdict") not in VERDICTS:
        return None
    run, sid = text(n.get("run"), 20), text(str(n.get("id", "")), 20)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run) or not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", sid):
        return None
    return {"run": run, "id": sid, "lat": round(lat, 5), "lon": round(lon, 5), "area_ha": round(area, 2),
            "kind": text(n.get("kind"), 60), "verdict": n["verdict"], "note": text(n.get("note"), 1500),
            "by": text(n.get("by"), 60), "at": text(n.get("at"), 20), "issue": issue, "github": login}


def main():
    ev = json.load(open(os.environ["GITHUB_EVENT_PATH"]))
    iss = ev["issue"]
    m = re.search(r"```json\s*(\{.*?\})\s*```", iss.get("body") or "", re.S)
    if not m:
        print("no json block"); open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a").write("added=0\n"); return
    try:
        notes = json.loads(m.group(1)).get("notes", [])
    except json.JSONDecodeError:
        notes = []
    good = [c for c in (clean(n, iss["number"], iss["user"]["login"]) for n in notes[:200] if isinstance(n, dict)) if c]
    try:
        db = json.load(open(DB))
    except FileNotFoundError:
        db = {"notes": []}
    keep = {(n["run"], n["id"]): n for n in db.get("notes", [])}
    for n in good:
        keep[(n["run"], n["id"])] = n
    db = {"updated": max([n["at"] for n in keep.values() if n.get("at")] or [None]), "notes": sorted(keep.values(), key=lambda n: (n["run"], n["id"]))}
    json.dump(db, open(DB, "w"), ensure_ascii=False, indent=1)
    print(f"{len(good)} of {len(notes)} notes added; {len(db['notes'])} in the database")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write(f"added={len(good)}\nsent={len(notes)}\ntotal={len(db['notes'])}\n")


if __name__ == "__main__":
    main()
