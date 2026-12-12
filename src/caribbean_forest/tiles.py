"""Sample tiles: the demo area every method runs on and the stakeholder labels."""
import zlib

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from shapely.geometry import box

from .io import CRS, LABELS, PROCESSED, best_source, footprint, load_layer, read_bounds, sites, valid

TILE_PX = 1024
RES = 0.12
TILE_M = TILE_PX * RES  # ~123 m
TILE_DIR = PROCESSED / "sample_tiles"
INDEX = TILE_DIR / "index.gpkg"


def select_tiles(per_class=2, min_valid=0.95, seed=0, only_sites=None):
    """Random tiles stratified by site x forest class (`Clase`), fully inside valid data.

    only_sites: restrict to these sites, e.g. to append a newly delivered orthomosaic.
    """
    rows = []
    for site in sites():
        if only_sites is not None and site not in only_sites:
            continue
        rng = np.random.default_rng([seed, zlib.crc32(site.encode())])  # per-site: new sites don't reshuffle old ones
        fp = footprint(site)
        safe = fp.buffer(-TILE_M / 2)  # tile centres here keep the whole tile inside the footprint
        forest = load_layer("forest_2025", bbox=fp.bounds).clip(safe)
        for clase, polys in forest.dissolve("Clase").geometry.items():
            picked, tries = 0, 0
            while picked < per_class and tries < 50:
                tries += 1
                pt = gpd.GeoSeries([polys], crs=CRS).sample_points(1, rng=rng).explode().iloc[0]
                if pt is None or pt.is_empty:
                    break
                tile = box(pt.x - TILE_M / 2, pt.y - TILE_M / 2, pt.x + TILE_M / 2, pt.y + TILE_M / 2)
                if any(tile.intersects(r["geometry"]) for r in rows):
                    continue
                a, _ = read_bounds(best_source(site), tile.bounds)
                if valid(a).mean() < min_valid:
                    continue
                rows.append(dict(tile_id=f"{site}_{clase.replace(' ', '-')}_{picked}",
                                 site=site, forest_class=clase, geometry=tile))
                picked += 1
    return gpd.GeoDataFrame(rows, crs=CRS)


def export_tiles(index):
    """Write each tile as an RGBA GeoTIFF and the index as a GeoPackage."""
    TILE_DIR.mkdir(parents=True, exist_ok=True)
    for r in index.itertuples():
        a, t = read_bounds(best_source(r.site), r.geometry.bounds)
        prof = dict(driver="GTiff", width=a.shape[2], height=a.shape[1], count=4, dtype="uint8",
                    crs=CRS, transform=t, compress="deflate", tiled=True, photometric="RGB")
        with rasterio.open(TILE_DIR / f"{r.tile_id}.tif", "w", **prof) as dst:
            dst.write(a)
            dst.colorinterp = [rasterio.enums.ColorInterp[c] for c in ("red", "green", "blue", "alpha")]
    index.to_file(INDEX)


def load_index():
    return gpd.read_file(INDEX)


def load_tile(tile_id):
    """(rgba[4,h,w], transform) for one exported sample tile."""
    with rasterio.open(TILE_DIR / f"{tile_id}.tif") as s:
        return s.read(), s.transform


def make_label_templates():
    """Empty crown/gap GeoPackages for the stakeholder. Never overwrites existing labels."""
    LABELS.mkdir(exist_ok=True)
    for name in ("crowns", "gaps"):
        out = LABELS / f"{name}.gpkg"
        if out.exists():
            continue
        empty = gpd.GeoDataFrame({"tile_id": pd.Series(dtype="str")},
                                 geometry=gpd.GeoSeries([], crs=CRS))
        empty.to_file(out, geometry_type="Polygon")


def load_labels(name):
    """Labelled polygons, or None if nobody has labelled anything yet."""
    p = LABELS / f"{name}.gpkg"
    if not p.exists():
        return None
    g = gpd.read_file(p).to_crs(CRS)
    return g if len(g) else None
