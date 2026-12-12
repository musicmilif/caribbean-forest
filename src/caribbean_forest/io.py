"""Paths, raster reading and ancillary layers shared by all notebooks."""
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import shapes
from rasterio.windows import from_bounds
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
ORTHO = DATA / "FOTOS AREAS"
LU = DATA / "USO_SUELO"
CACHE = ROOT / "cache"
PROCESSED = ROOT / "processed"
OUTPUTS = ROOT / "outputs"
LABELS = ROOT / "labels"
CRS = "EPSG:5367"

LAYERS = {
    "forest_2025": LU / "BOSQUE/cobertura_forestal_2025.gpkg",
    "mature_forest": LU / "BOSQUE/Bosque_maduro.gpkg",
    "deforestation": LU / "DEFORESTACION_2000_2024/Deforestacion_2001_2024.gpkg",
    "buildings": LU / "URBANO/urbano_talamanca.gpkg",
}


def sites():
    """{site: {"12cm": path, "20cm": path}} for orthomosaics that exist."""
    out = {}
    for f in sorted(ORTHO.glob("*.tif")):
        for res in ("12cm", "20cm"):
            if f.stem.endswith(res):
                out.setdefault(f.stem.removesuffix(res), {})[res] = f
    return out


def cog_path(site, res="12cm"):
    return PROCESSED / f"{site}{res}_cog.tif"


def best_source(site, res="12cm"):
    """The COG if it has been built (fast windowed reads), else the striped original."""
    cog = cog_path(site, res)
    return cog if cog.exists() else sites()[site][res]


def thumb(path, max_px=2000):
    """Nearest-neighbour decimated RGBA read, cached as .npz."""
    CACHE.mkdir(exist_ok=True)
    out = CACHE / f"{Path(path).stem}_thumb{max_px}.npz"
    if out.exists():
        z = np.load(out)
        return z["a"], rasterio.Affine(*z["t"])
    with rasterio.open(path) as s:
        k = max(s.width, s.height) / max_px
        h, w = int(s.height / k), int(s.width / k)
        a = s.read(out_shape=(4, h, w), resampling=Resampling.nearest)
        t = s.transform * s.transform.scale(s.width / w, s.height / h)
    np.savez_compressed(out, a=a, t=np.array(t)[:6])
    return a, t


def valid(rgba):
    """Valid-pixel mask from the alpha band (band first).

    Cahuita/Punta Uva use alpha 0/255; Puerto Viejo fills the background with RGBA (240,240,240,240)
    and feathers edges with 241-254, so only alpha == 255 counts as valid everywhere.
    """
    return rgba[3] == 255


def footprint(site):
    """Valid-data outline (from the decimated alpha band) as a shapely geometry in EPSG:5367."""
    a, t = thumb(sites()[site].get("20cm") or best_source(site))
    ok = valid(a)
    polys = [shape(g) for g, v in shapes(ok.astype("uint8"), mask=ok, transform=t) if v]
    return gpd.GeoSeries(polys, crs=CRS).union_all()


def exg(rgb):
    """Excess Green on chromatic coordinates; rgb has channels last."""
    rgb = rgb.astype("float32")
    c = rgb / np.clip(rgb.sum(-1, keepdims=True), 1, None)
    return 2 * c[..., 1] - c[..., 0] - c[..., 2]


def load_layer(name, bbox=None):
    """Ancillary layer reprojected to EPSG:5367 with repaired geometries.

    bbox: optional (minx, miny, maxx, maxy) in EPSG:5367 to read only part of the layer.
    """
    if bbox is not None:
        bbox = tuple(gpd.GeoSeries.from_xy([bbox[0], bbox[2]], [bbox[1], bbox[3]], crs=CRS)
                     .to_crs(4326).total_bounds)
    g = gpd.read_file(LAYERS[name], bbox=bbox).to_crs(CRS)
    g["geometry"] = g.make_valid()
    return g


def read_bounds(path, bounds):
    """Read RGBA inside (minx, miny, maxx, maxy). Returns (array[4,h,w], transform)."""
    with rasterio.open(path) as s:
        win = from_bounds(*bounds, transform=s.transform).round_offsets().round_lengths()
        return s.read(window=win, boundless=True, fill_value=0), s.window_transform(win)
