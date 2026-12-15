"""
Sentinel-2 true-colour images of the planned Blue Nile dam sites, same season one year apart,
plus a simple change measure: area that became bare / disturbed ground (BSI rise) within 4 km.
Writes data/dam_sites/img/<site>_<period>.png and data/dam_sites/img/change.json
"""
import json, math, os, ee

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "dam_sites", "img")
SITES = {"mandaya": (35.5758, 10.0609), "beko_abo": (37.0347, 10.2910), "karadobi": (37.6713, 9.8641),
         "gerd_reference": (35.0931, 11.2153)}
PERIODS = {"2025": ("2025-10-15", "2025-12-14"), "2026": ("2026-10-15", "2026-12-14")}


def init():
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)


def comp(region, start, end):
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    col = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(region).filterDate(start, end)
           .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 60)).linkCollection(cs, ["cs_cdf"])
           .map(lambda i: i.updateMask(i.select("cs_cdf").gte(0.6))))
    return col.median(), col.size()


def bsi(img):
    b, r, n, s = [img.select(x) for x in ("B2", "B4", "B8", "B11")]
    return s.add(r).subtract(n.add(b)).divide(s.add(r).add(n).add(b))


if __name__ == "__main__":
    init()
    os.makedirs(OUT, exist_ok=True)
    change = {}
    for name, (lon, lat) in SITES.items():
        region = ee.Geometry.Point([lon, lat]).buffer(4000).bounds()
        imgs = {}
        for per, (a, b) in PERIODS.items():
            img, n = comp(region, a, b)
            imgs[per] = img
            # computePixels needs only the computation permission (thumbnails need a writer role)
            dy, dx = 4000 / 110540, 4000 / (111320 * math.cos(math.radians(lat)))
            png = ee.data.computePixels({
                "expression": img.visualize(bands=["B4", "B3", "B2"], min=0, max=3000, gamma=1.3),
                "fileFormat": "PNG",
                "grid": {"dimensions": {"width": 800, "height": 800},
                         "affineTransform": {"scaleX": 2 * dx / 800, "shearX": 0, "translateX": lon - dx,
                                             "shearY": 0, "scaleY": -2 * dy / 800, "translateY": lat + dy},
                         "crsCode": "EPSG:4326"}})
            with open(os.path.join(OUT, f"{name}_{per}.png"), "wb") as f:
                f.write(png)
            change.setdefault(name, {})[f"scenes_{per}"] = n.getInfo()
        new_bare = bsi(imgs["2026"]).gt(0.1).And(bsi(imgs["2025"]).lt(0.0)).selfMask()
        area = new_bare.multiply(ee.Image.pixelArea()).reduceRegion(ee.Reducer.sum(), region, 10, maxPixels=1e9)
        change[name]["new_bare_km2"] = (area.getInfo().get("constant") or 0) / 1e6
        change[name]["lon"], change[name]["lat"] = lon, lat
        print(name, change[name], flush=True)
    with open(os.path.join(OUT, "change.json"), "w") as f:
        json.dump(change, f, indent=1)
