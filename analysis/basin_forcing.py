"""Monthly rain and potential evaporation for the Abay (Blue Nile) sub-basins above GERD.

Sub-basins are the areas between nodes (Lake Tana outlet, dams and proposed dam sites),
built from HydroBASINS level 12. Rain: CHIRPS pentads summed by month. Potential
evaporation: TerraClimate (months after its last image use its 1991-2020 monthly mean).
Output: data/basin/abay_forcing.json
"""
import json, os, sys, time, datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "basin")
BBOX = [33.5, 7.0, 40.5, 13.6]

# name, lat, lon, kind
NODES = [
    ("tana", "Lake Tana outlet", 11.600, 37.394, "lake"),
    ("fincha", "Fincha", 9.55785, 37.366, "dam"),
    ("karadobi", "Karadobi", 9.893994, 37.839018, "proposed"),
    ("arjo", "Arjo Didessa", 8.52203, 36.6674, "dam"),
    ("beko", "Beko Abo", 10.36507, 36.571026, "proposed"),
    ("mandaya", "Upper Mandaya", 10.011006, 35.83897, "proposed"),
    ("gerd", "GERD", 11.2157, 35.0936, "dam"),
]


def init():
    import ee
    sa, key, prj = os.environ.get("EE_SERVICE_ACCOUNT"), os.environ.get("EE_KEY_JSON"), os.environ.get("EE_PROJECT")
    ee.Initialize(ee.ServiceAccountCredentials(sa, key_data=key), project=prj) if sa and key else ee.Initialize(project=prj)
    return ee


def retry(fn, tries=5):
    for k in range(tries):
        try:
            return fn()
        except Exception as e:
            if k == tries - 1:
                raise
            print("  retry:", str(e)[:160]); time.sleep(10 * (k + 1))


def main():
    ee = init()
    req = json.load(open(os.path.join(OUT, "request.json")))
    if req.get("skip_forcing"):
        print("skip_forcing set: keeping abay_forcing.json"); return 0
    start = req.get("start", "1981-01")
    region = ee.Geometry.Rectangle(BBOX)
    hb = ee.FeatureCollection("WWF/HydroSHEDS/v1/Basins/hybas_12").filterBounds(region)
    cols = retry(lambda: hb.reduceColumns(ee.Reducer.toList(4), ["HYBAS_ID", "NEXT_DOWN", "UP_AREA", "SUB_AREA"]).get("list").getInfo())
    info = {int(a): (int(b), float(c), float(d)) for a, b, c, d in cols}
    print("basins in box:", len(info))
    ups = {}
    for h, (nd, _, _) in info.items():
        ups.setdefault(nd, []).append(h)

    # snap each node to the basin with the largest upstream area within 3 km
    nodes = []
    for key, name, lat, lon, kind in NODES:
        pt = ee.Geometry.Point([lon, lat])
        near = retry(lambda: hb.filterBounds(pt.buffer(3000)).reduceColumns(ee.Reducer.toList(2), ["HYBAS_ID", "UP_AREA"]).get("list").getInfo())
        hid, up = max(near, key=lambda r: r[1])
        hid = int(hid)
        seen, stack = set(), [hid]
        while stack:
            h = stack.pop()
            if h in seen:
                continue
            seen.add(h); stack.extend(ups.get(h, []))
        nodes.append(dict(key=key, name=name, lat=lat, lon=lon, kind=kind, hybas=hid, up_area_km2=round(up), basins=seen))
        print(f"{key}: hybas {hid}, upstream {up:,.0f} km2, {len(seen)} units")

    # zone = the most upstream node whose catchment holds the unit
    order = sorted(nodes, key=lambda n: n["up_area_km2"])
    zone_of = {}
    for zi, n in enumerate(order):
        for h in n["basins"]:
            zone_of.setdefault(h, zi + 1)
    for zi, n in enumerate(order):
        mine = [h for h, z in zone_of.items() if z == zi + 1]
        n["zone"] = zi + 1
        n["zone_area_km2"] = round(sum(info[h][2] for h in mine))
        # next node downstream: smallest catchment that contains this node's basin, other than itself
        dn = [m for m in order if m is not n and n["hybas"] in m["basins"]]
        n["down"] = dn[0]["key"] if dn else None
    parts = []
    for n in order:
        ids = [h for h, z in zone_of.items() if z == n["zone"]]
        parts.append(hb.filter(ee.Filter.inList("HYBAS_ID", ids)).map(lambda f, z=n["zone"]: f.set("zone", z)))
    zfc = ee.FeatureCollection(parts).flatten()
    zimg = zfc.reduceToImage(["zone"], ee.Reducer.first()).rename("zone").toInt()

    # zone outlines for the map
    vec = zimg.reduceToVectors(geometry=region, scale=1500, geometryType="polygon", labelProperty="zone", maxPixels=1e10)
    vec = vec.map(lambda f: f.setGeometry(f.geometry().simplify(1500)))
    gj = retry(lambda: vec.getInfo())
    feats = {}
    for f in gj["features"]:
        z = int(f["properties"]["zone"])
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for p in polys:
            feats.setdefault(z, []).append([[[round(x, 3), round(y, 3)] for x, y in ring] for ring in p])

    # monthly series
    today = dt.date.today()
    last = dt.date(today.year, today.month, 1) - dt.timedelta(days=1)
    y0, m0 = map(int, start.split("-"))
    months = []
    y, m = y0, m0
    while (y, m) <= (last.year, last.month):
        months.append(f"{y:04d}-{m:02d}"); m += 1
        if m == 13:
            y, m = y + 1, 1
    chirps = ee.ImageCollection("UCSB-CHG/CHIRPS/PENTAD")
    terra = ee.ImageCollection("IDAHO_EPSCOR/TERRACLIMATE").select("pet")
    tlast = retry(lambda: ee.Date(terra.aggregate_max("system:time_start")).format("YYYY-MM").getInfo())
    clast = retry(lambda: ee.Date(chirps.aggregate_max("system:time_start")).format("YYYY-MM-dd").getInfo())
    print("TerraClimate to", tlast, "· CHIRPS to", clast)
    red = ee.Reducer.mean().group(groupField=1, groupName="zone")

    def zone_means(img):
        d = img.addBands(zimg).reduceRegion(red, region, 5566, maxPixels=1e10).get("groups")
        return ee.Feature(None, {"g": d})

    P, E = {}, {}
    for yr in sorted({mo[:4] for mo in months}):
        ms = [mo for mo in months if mo[:4] == yr]
        imgs = []
        for mo in ms:
            a = ee.Date(mo + "-01"); b = a.advance(1, "month")
            imgs.append(chirps.filterDate(a, b).sum().rename("v").set("m", mo))
        out = retry(lambda: ee.FeatureCollection([zone_means(i).set("m", i.get("m")) for i in imgs]).getInfo())
        for f in out["features"]:
            mo = f["properties"]["m"]
            P[mo] = {int(g["zone"]): round(g["mean"], 1) for g in f["properties"]["g"]}
        pe = [mo for mo in ms if mo <= tlast]
        if pe:
            imgs = [terra.filterDate(ee.Date(mo + "-01"), ee.Date(mo + "-01").advance(1, "month")).first().multiply(0.1).rename("v").set("m", mo) for mo in pe]
            out = retry(lambda: ee.FeatureCollection([zone_means(i).set("m", i.get("m")) for i in imgs]).getInfo())
            for f in out["features"]:
                E[f["properties"]["m"]] = {int(g["zone"]): round(g["mean"], 1) for g in f["properties"]["g"]}
        print(yr, "done", flush=True)

    # PET climatology for months after TerraClimate's last image
    clim = {}
    for mo, d in E.items():
        if "1991" <= mo[:4] <= "2020":
            for z, v in d.items():
                clim.setdefault((int(mo[5:]), z), []).append(v)
    clim = {k: round(sum(v) / len(v), 1) for k, v in clim.items()}
    pet_filled = []
    for mo in months:
        if mo not in E:
            E[mo] = {z: clim[(int(mo[5:]), z)] for z in range(1, len(order) + 1)}
            pet_filled.append(mo)

    zones = []
    for n in order:
        z = n["zone"]
        zones.append(dict(key=n["key"], name=n["name"], kind=n["kind"], lat=n["lat"], lon=n["lon"], zone=z,
                          down=n["down"], up_area_km2=n["up_area_km2"], zone_area_km2=n["zone_area_km2"],
                          rain_mm=[P[mo].get(z) for mo in months], pet_mm=[E[mo].get(z) for mo in months],
                          outline=feats.get(z, [])))
    res = dict(generated=dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), months=months,
               sources={"rain": "CHIRPS pentad v2, summed by month (UCSB-CHG/CHIRPS/PENTAD)",
                        "pet": "TerraClimate potential evaporation (IDAHO_EPSCOR/TERRACLIMATE)",
                        "basins": "HydroBASINS level 12 (WWF/HydroSHEDS/v1/Basins/hybas_12)"},
               chirps_to=clast, terraclimate_to=tlast, pet_climatology_months=pet_filled, zones=zones)
    json.dump(res, open(os.path.join(OUT, "abay_forcing.json"), "w"), separators=(",", ":"))
    print("wrote", len(months), "months for", len(zones), "zones")


if __name__ == "__main__":
    sys.exit(main())
