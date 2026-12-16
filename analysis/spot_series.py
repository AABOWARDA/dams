"""
Sentinel-2 true-colour time series of one spot: one cloud-masked median per period,
square window around the point. Reads data/spot/request.json, writes data/spot/<name>/<i>_<label>.png
{"name": "abay8", "lon": 34.969, "lat": 11.229, "half_m": 1500, "px": 600,
 "periods": [["2024-12-01","2025-02-28","Dec24-Feb25"], ...]}
"""
import json, math, os, ee
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
R = json.load(open(os.path.join(ROOT, "data", "spot", "request.json")))
for r in (R["spots"] if "spots" in R else [R]):
  r = dict(R, **r)
  out = os.path.join(ROOT, "data", "spot", r["name"]); os.makedirs(out, exist_ok=True)
  lon, lat, half, px = r["lon"], r["lat"], r.get("half_m", 1500), r.get("px", 600)
  dy, dx = half / 110540, half / (111320 * math.cos(math.radians(lat)))
  box = ee.Geometry.Rectangle([lon - dx, lat - dy, lon + dx, lat + dy])
  cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
  meta = []
  for i, (a, b, lab) in enumerate(r["periods"], 1):
      col = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(box).filterDate(a, ee.Date(b).advance(1, "day"))
             .linkCollection(cs, ["cs_cdf"]).map(lambda im: im.updateMask(im.select("cs_cdf").gte(0.6))))
      n = col.size().getInfo()
      if n == 0:
          meta.append({"i": i, "label": lab, "images": 0}); continue
      vis = col.median().visualize(bands=["B4", "B3", "B2"], min=0, max=3000, gamma=1.3)
      cross = ee.Image().byte().paint(ee.FeatureCollection([ee.Feature(ee.Geometry.Point([lon, lat]).buffer(60))]), 1, 2).visualize(palette=["ffff00"])
      png = ee.data.computePixels({"expression": vis.blend(cross), "fileFormat": "PNG",
          "grid": {"dimensions": {"width": px, "height": px},
                   "affineTransform": {"scaleX": 2 * dx / px, "shearX": 0, "translateX": lon - dx,
                                       "shearY": 0, "scaleY": -2 * dy / px, "translateY": lat + dy}, "crsCode": "EPSG:4326"}})
      open(os.path.join(out, f"{i:02d}_{lab}.png"), "wb").write(png)
      meta.append({"i": i, "label": lab, "images": n}); print(lab, n, flush=True)
  json.dump(meta, open(os.path.join(out, "meta.json"), "w"), indent=1)
