"""Nightly watch around the proposed dams (tab 6), second engine: Microsoft Planetary Computer.

Same circles, confirmation, alerts and Telegram as dam_watch.py (Earth Engine), through watch_common.run_watch.
No Earth Engine and no Dynamic World: Sentinel-2 L2A (cloud mask from SCL) and Sentinel-1 RTC are read
straight from Planetary Computer's STAC catalogue (no account, no key) at 20 m.

Optical change, against BOTH the 90-day baseline and the same month one year earlier (+-30 days), each
summarised as its 20th-percentile NDVI (its driest state) and its highest MNDWI:
  bare ground or built  NDVI dropped by >= 0.25 below both, bare-soil index > 0.1, bright (red >= 0.14: burn
                        scars and leaf-off woodland are darker and left out),
                        not cropland or water in ESA WorldCover / either baseline
  trees cleared         NDVI >= 0.6 in both baselines, now <= 0.3
  new water             MNDWI < 0 in both baselines, now > 0.2 (and NDVI < 0.1)
Radar change: VV and VH both 3 dB or more above the 90th percentile, or below the 10th percentile, of both
windows of the same orbit (3x3 median filtered), outside water; 1 ha or more.

Files (data/watch_pc/): state.json, alerts.json, alerts/<id>.png, log.txt
Baseline composites are cached in $DAMWATCH_CACHE (GitHub Actions cache) and reused all month.
Usage: python3 analysis/dam_watch_pc.py [--dams p01,p03] [--no-send] [--test]
"""
import argparse, datetime as dt, math, os, sys, time
import numpy as np
from watch_common import ROOT, RADIUS_M, MIN_HA, dams_list, picture_box, compose_picture, run_watch

OUT = os.path.join(ROOT, "data", "watch_pc")
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
RES = 20                                  # metres
CACHE = os.environ.get("DAMWATCH_CACHE", os.path.join(ROOT, ".cache", "damwatch_pc"))
CLEAR_SCL = [2, 4, 5, 6, 7, 11]           # dark, vegetation, bare, water, unclassified, snow (not cloud, shadow, cirrus, nodata)
S2_BANDS = ["B02", "B03", "B04", "B08", "B11", "SCL"]
MAX_CLOUD = 80                            # scene cloud cover (%) above which an image is not even read


def retry(fn, tries=4, wait=15):
    for k in range(tries):
        try:
            return fn()
        except Exception as e:
            if k == tries - 1:
                raise
            print("   retry:", str(e)[:150], flush=True); time.sleep(wait * (k + 1))


def month_start(d):
    return d.replace(day=1)


class PC:
    name, label = "pc", "Microsoft Planetary Computer"

    def __init__(self):
        import pystac_client, planetary_computer, dask
        from odc.stac import configure_rio
        configure_rio(cloud_defaults=True)                      # GDAL settings for reading COGs over HTTP
        dask.config.set(scheduler="threads", num_workers=16)    # reads are I/O bound
        self.cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
        os.makedirs(CACHE, exist_ok=True)

    # ---------- reading ----------
    def search(self, coll, bbox, t0, t1, query=None):
        dtr = f"{t0}/{t1}" if t0 else None
        return retry(lambda: list(self.cat.search(collections=[coll], bbox=bbox, datetime=dtr, query=query).items()))

    def load(self, items, bands, gbox, groupby="solar_day"):
        from odc.stac import load
        rs = {b: ("nearest" if b in ("SCL", "map") else "bilinear") for b in bands}
        return retry(lambda: load(items, bands=bands, geobox=gbox, groupby=groupby, chunks={}, resampling=rs,
                                  fail_on_error=False).compute())

    def s2_stack(self, ctx, t0, t1):
        """All Sentinel-2 days in [t0, t1): dict date -> (ndvi, mndwi, bsi, clear, red) float32/bool arrays."""
        its = self.search("sentinel-2-l2a", ctx["bbox_ll"], t0, t1, {"eo:cloud_cover": {"lt": MAX_CLOUD}})
        if not its:
            return {}
        ds = self.load(its, S2_BANDS, ctx["gbox"])
        out = {}
        for k in range(ds.sizes["time"]):
            d = str(np.datetime_as_string(ds.time.values[k], unit="D"))
            refl = {b: np.clip(ds[b].values[k].astype("float32") - 1000, 0, None) / 1e4 for b in ("B02", "B03", "B04", "B08", "B11")}
            scl = ds["SCL"].values[k]
            clear = np.isin(scl, CLEAR_SCL) & (refl["B04"] > 0)
            ndvi = (refl["B08"] - refl["B04"]) / (refl["B08"] + refl["B04"] + 1e-6)
            mndwi = (refl["B03"] - refl["B11"]) / (refl["B03"] + refl["B11"] + 1e-6)
            a, b = refl["B11"] + refl["B04"], refl["B08"] + refl["B02"]
            bsi = (a - b) / (a + b + 1e-6)
            out[d] = (ndvi, mndwi, bsi, clear, refl["B04"])
        return out

    def composite(self, ctx, t0, t1):
        """Of the clear Sentinel-2 days in [t0, t1): 20th-percentile NDVI (its driest-looking state: a field
        harvested or grass dried in that window counts as already bare) and the highest MNDWI (water there at
        any time). Cached on disk."""
        f = os.path.join(CACHE, f"{ctx['dam']}_s2v2_{t0}_{t1}.npz")
        if os.path.exists(f):
            z = np.load(f); return z["ndvi_lo"], z["mndwi_hi"]
        st = self.s2_stack(ctx, t0, t1)
        if not st:
            nan = np.full(ctx["shape"], np.nan, "float32"); return nan, nan
        ndvi = np.stack([np.where(v[3], v[0], np.nan) for v in st.values()])
        mndwi = np.stack([np.where(v[3], v[1], np.nan) for v in st.values()])
        with np.errstate(all="ignore"):
            lo = np.nanpercentile(ndvi, 20, axis=0).astype("float32")
            hi = np.nanmax(mndwi, axis=0).astype("float32")
        np.savez_compressed(f, ndvi_lo=lo, mndwi_hi=hi)
        return lo, hi

    def s1_items(self, ctx, t0, t1):
        its = self.search("sentinel-1-rtc", ctx["bbox_ll"], t0, t1)
        return [i for i in its if i.properties.get("sar:instrument_mode", "IW") == "IW" and "vh" in i.assets and "vv" in i.assets]

    def s1_db(self, ctx, items):
        ds = self.load(items, ["vv", "vh"], ctx["gbox"], groupby="solar_day")
        res = []
        for k in range(ds.sizes["time"]):
            vv, vh = ds["vv"].values[k].astype("float32"), ds["vh"].values[k].astype("float32")
            ok = (vv > 0) & (vh > 0)
            with np.errstate(all="ignore"):
                res.append(np.where(ok, 10 * np.log10(vv), np.nan)); res.append(np.where(ok, 10 * np.log10(vh), np.nan))
        return np.array(res[0::2]), np.array(res[1::2])

    def s1_composite(self, ctx, orb, t0, t1):
        """10th and 90th percentile of VV and VH (dB, 3x3 median filtered) over [t0, t1), one orbit: the range
        the ground went through in that window (wet and dry, green and harvested). Cached on disk."""
        from scipy.ndimage import median_filter
        f = os.path.join(CACHE, f"{ctx['dam']}_s1v2_{orb}_{t0}_{t1}.npz")
        if os.path.exists(f):
            z = np.load(f); return z["lo"], z["hi"]
        its = [i for i in self.s1_items(ctx, t0, t1) if i.properties.get("sat:relative_orbit") == orb]
        if not its:
            nan = np.full((2,) + ctx["shape"], np.nan, "float32"); return nan, nan
        vv, vh = self.s1_db(ctx, its)
        st = np.stack([vv, vh])                                      # pol, time, y, x
        st = np.stack([[median_filter(np.nan_to_num(a, nan=-99), size=3) for a in p] for p in st])
        st[st < -90] = np.nan
        with np.errstate(all="ignore"):
            lo = np.nanpercentile(st, 10, axis=1).astype("float32"); hi = np.nanpercentile(st, 90, axis=1).astype("float32")
        np.savez_compressed(f, lo=lo, hi=hi)
        return lo, hi

    # ---------- engine interface ----------
    def prepare(self, dam, b0, b1):
        import pyproj
        from odc.geo.geobox import GeoBox
        zone = int((dam["lon"] + 180) // 6) + 1
        epsg = (32600 if dam["lat"] >= 0 else 32700) + zone
        fwd = pyproj.Transformer.from_crs(4326, epsg, always_xy=True)
        x, y = fwd.transform(dam["lon"], dam["lat"])
        h = RADIUS_M + 2 * RES
        gbox = GeoBox.from_bbox((x - h, y - h, x + h, y + h), crs=f"epsg:{epsg}", resolution=RES)
        A = gbox.affine; ny, nx = gbox.shape
        xs = A.c + A.a * (np.arange(nx) + 0.5); ys = A.f + A.e * (np.arange(ny) + 0.5)
        circle = (xs[None, :] - x) ** 2 + (ys[:, None] - y) ** 2 <= RADIUS_M ** 2
        inv = pyproj.Transformer.from_crs(epsg, 4326, always_xy=True)
        lo0, la0 = inv.transform(x - h, y - h); lo1, la1 = inv.transform(x + h, y + h)
        ctx = {"dam": dam["id"], "gbox": gbox, "shape": (ny, nx), "circle": circle, "inv": inv,
               "bbox_ll": [lo0, la0, lo1, la1], "b0": str(b0), "b1": str(b1), "s2": {}, "ly": {}, "s1base": {}}
        # land cover (ESA WorldCover, newest map): cropland 40, water 80
        f = os.path.join(CACHE, f"{dam['id']}_worldcover.npy")
        if os.path.exists(f):
            wc = np.load(f)
        else:
            its = self.search("esa-worldcover", ctx["bbox_ll"], None, None)   # items carry no single datetime
            key = lambda i: str(i.properties.get("start_datetime") or i.properties.get("datetime") or "")
            newest = max(key(i) for i in its)
            its = [i for i in its if key(i) == newest]
            wc = self.load(its, ["map"], gbox, groupby="solar_day")["map"].values[0].astype("uint8")
            np.save(f, wc)
        ctx["crop"], ctx["wc_water"] = wc == 40, wc == 80
        ctx["base"] = self.composite(ctx, str(b0), str(b1))
        return ctx

    def ly_for(self, ctx, date):
        """Same month one year earlier (+-30 days), one composite per calendar month."""
        m = month_start(dt.date.fromisoformat(date))
        if m not in ctx["ly"]:
            t0 = m.replace(year=m.year - 1) - dt.timedelta(days=30)
            ctx["ly"][m] = self.composite(ctx, str(t0), str(t0 + dt.timedelta(days=91)))
        return ctx["ly"][m]

    def s2_new(self, ctx, after, before, done):
        st = self.s2_stack(ctx, after, before)
        out = []
        circ = ctx["circle"]
        for d, v in sorted(st.items()):
            iid = "S2_" + d
            if iid in done:
                continue
            ctx["s2"][iid] = v
            out.append({"id": iid, "date": d, "clear": round(float(v[3][circ].mean()), 2)})
        return out

    def water_before(self, ctx, ly):
        with np.errstate(invalid="ignore"):
            return ctx["wc_water"] | (ctx["base"][1] > 0) | (ly[1] > 0)    # water at any time in either window

    def s2_change(self, ctx, im):
        ndvi, mndwi, bsi, clear, red = ctx["s2"].pop(im["id"])
        bn, bm = ctx["base"]; ly = self.ly_for(ctx, im["date"]); ln, lm = ly
        with np.errstate(invalid="ignore"):
            valid = clear & ctx["circle"] & np.isfinite(bn) & np.isfinite(ln)
            ref = np.fmin(bn, ln)              # the driest state seen in either window
            burnt = red < 0.08                 # fresh burn scars are dark; dug ground is bright (red >= 0.14),
            #                                    leaf-off woodland and dry grass mostly stay below that
            bare = (ndvi <= ref - 0.25) & (bsi > 0.1) & (red >= 0.14) & ~ctx["crop"] & ~self.water_before(ctx, ly)
            trees = (bn >= 0.6) & (ln >= 0.6) & (ndvi <= 0.3) & ~bare & ~burnt     # green all through both windows
            water = (bm < 0) & (lm < 0) & (mndwi > 0.2) & (ndvi < 0.1)
        cls = np.zeros(ctx["shape"], "uint8")
        cls[trees] = 2; cls[bare] = 1; cls[water] = 3
        cls[~valid] = 0
        return self.vectors(ctx, cls, MIN_HA)

    def s1_new(self, ctx, after, before, done):
        its = self.s1_items(ctx, after, before)
        groups = {}
        for i in its:
            d = i.datetime.date().isoformat(); orb = i.properties.get("sat:relative_orbit")
            groups.setdefault((d, orb), []).append(i)
        out = []
        for (d, orb), L in sorted(groups.items()):
            iid = f"S1_{d}_{orb}"
            if iid not in done:
                ctx.setdefault("s1items", {})[iid] = L
                out.append({"id": iid, "date": d, "orb": orb})
        return out

    def s1_change(self, ctx, im):
        from scipy.ndimage import median_filter
        orb = im["orb"]
        vv, vh = self.s1_db(ctx, ctx["s1items"].pop(im["id"]))
        new = np.stack([median_filter(np.nan_to_num(vv[0], nan=-99), size=3), median_filter(np.nan_to_num(vh[0], nan=-99), size=3)])
        new[new < -90] = np.nan
        blo, bhi = self.s1_composite(ctx, orb, ctx["b0"], ctx["b1"])
        m = month_start(dt.date.fromisoformat(im["date"]))
        t0 = m.replace(year=m.year - 1) - dt.timedelta(days=30)
        llo, lhi = self.s1_composite(ctx, orb, str(t0), str(t0 + dt.timedelta(days=91)))
        with np.errstate(invalid="ignore"):
            # 3 dB outside the whole range seen in both windows, in VV and VH alike
            up = ((new - np.fmax(bhi, lhi)) >= 3).all(axis=0)
            down = ((np.fmin(blo, llo) - new) >= 3).all(axis=0)
        ly = self.ly_for(ctx, im["date"])
        ok = ctx["circle"] & np.isfinite(new).all(axis=0) & np.isfinite(blo).all(axis=0) & np.isfinite(llo).all(axis=0) & ~self.water_before(ctx, ly)
        cls = np.where((up | down) & ok, 4, 0).astype("uint8")
        return self.vectors(ctx, cls, 1.0)

    def vectors(self, ctx, cls, min_ha):
        """Connected patches (8-neighbour) of each class, >= min_ha, as lon/lat polygons."""
        from scipy import ndimage as ndi
        import rasterio.features
        from shapely.geometry import shape, mapping
        from shapely.ops import transform, unary_union
        min_px = math.ceil(min_ha * 1e4 / RES ** 2)
        feats = []
        for c in (1, 2, 3, 4):
            lab, n = ndi.label(cls == c, structure=np.ones((3, 3)))
            if n == 0:
                continue
            sizes = ndi.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
            keep = np.zeros(n + 1, bool); keep[1:] = sizes >= min_px
            big = np.where(keep[lab], lab, 0).astype("int32")
            polys = {}
            for geom, v in rasterio.features.shapes(big, mask=big > 0, transform=ctx["gbox"].affine, connectivity=8):
                polys.setdefault(int(v), []).append(shape(geom))
            for v, ps in polys.items():
                g = unary_union(ps).buffer(0).simplify(15)
                feats.append({"geometry": mapping(transform(ctx["inv"].transform, g)),
                              "properties": {"cls": c, "area": float(sizes[v - 1]) * RES ** 2}})
        feats.sort(key=lambda f: -f["properties"]["area"])
        return feats[:200]

    def picture(self, ctx, ch, dam, b0, b1, after_id, path):
        from odc.geo.geobox import GeoBox
        from PIL import Image
        half = picture_box(ch)
        dy, dx = half / 110540, half / (111320 * math.cos(math.radians(ch["lat"])))
        x0, y0 = ch["lon"] - dx, ch["lat"] + dy
        gb = GeoBox.from_bbox((ch["lon"] - dx, ch["lat"] - dy, ch["lon"] + dx, ch["lat"] + dy), crs="epsg:4326", shape=(512, 512))
        bb = [ch["lon"] - dx, ch["lat"] - dy, ch["lon"] + dx, ch["lat"] + dy]

        def rgb(t0, t1, only=None, mask=True):
            its = self.search("sentinel-2-l2a", bb, t0, t1, {"eo:cloud_cover": {"lt": MAX_CLOUD}})
            if only:
                its = [i for i in its if i.datetime.date().isoformat() == only]
            ds = self.load(its, ["B02", "B03", "B04", "SCL"], gb)
            clear = np.isin(ds["SCL"].values, CLEAR_SCL) if mask else (ds["B04"].values > 0)
            ch_ = []
            for b in ("B04", "B03", "B02"):
                v = np.where(clear, ds[b].values.astype("float32") - 1000, np.nan)
                with np.errstate(all="ignore"):
                    v = np.nanmedian(v, axis=0)
                ch_.append(np.nan_to_num(np.clip((v / 3000) ** (1 / 1.3), 0, 1) * 255))
            return Image.fromarray(np.dstack(ch_).astype("uint8"))

        before = rgb(b0, b1)
        if after_id:
            d = after_id.replace("S2_", "")
            after = rgb(d, str(dt.date.fromisoformat(d) + dt.timedelta(days=1)), only=d, mask=False); lab = "After: " + d
        else:
            t = dt.date.fromisoformat(ch["last_seen"])
            after = rgb(str(t - dt.timedelta(days=30)), str(t + dt.timedelta(days=1))); lab = "After: 30 days to " + ch["last_seen"]
        compose_picture(before, after, (x0, y0, 2 * dx / 512, 2 * dy / 512), ch, dam, b0, b1, lab, half, path, self.label)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dams", default=""); ap.add_argument("--no-send", action="store_true")
    ap.add_argument("--force", action="store_true", help="kept for the shared workflow; this engine has no start date")
    ap.add_argument("--test", action="store_true", help="write to data/watch_pc/test/ and never send")
    ap.add_argument("--extra", default="", help="test only: extra points id:lat:lon[,id:lat:lon]")
    a = ap.parse_args()
    out = OUT
    if a.test:
        out = os.path.join(OUT, "test"); a.no_send = True
    os.makedirs(os.path.join(out, "alerts"), exist_ok=True)
    dams = dams_list()
    if a.dams:
        keep = set(a.dams.split(",")); dams = [d for d in dams if d["id"] in keep]
    if a.extra and a.test:                       # a known site, to check that the engine sees real change
        for e in a.extra.split(","):
            i, la, lo = e.split(":")
            dams.append({"id": i, "name": "test site " + i, "basin": "test", "lat": float(la), "lon": float(lo), "radius_m": RADIUS_M})
    return run_watch(PC(), out, a, dams)


if __name__ == "__main__":
    sys.exit(main())
