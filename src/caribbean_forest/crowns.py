"""Common crown output schema, raster-to-polygon helpers and evaluation."""
import geopandas as gpd
import numpy as np
import pandas as pd
from rasterio.features import shapes
from shapely.geometry import shape

from .io import CRS, OUTPUTS

COLUMNS = ["method", "tile_id", "forest_class", "score", "area_m2", "diameter_m", "geometry"]


def to_crowns(geoms, method, tile_id=None, forest_class=None, scores=None):
    """GeoDataFrame in the shared schema. diameter_m is the equivalent-circle diameter."""
    g = gpd.GeoDataFrame(geometry=gpd.GeoSeries(list(geoms), crs=CRS))
    g["method"] = method
    g["tile_id"] = tile_id
    g["forest_class"] = forest_class
    g["score"] = np.nan if scores is None else np.asarray(scores, dtype="float64")
    g["area_m2"] = g.area
    g["diameter_m"] = 2 * np.sqrt(g["area_m2"] / np.pi)
    return g[COLUMNS]


def labels_to_polygons(label_img, transform):
    """Integer label image (0 = background) -> list of polygons, one per label."""
    out = {}
    for geom, v in shapes(label_img.astype("int32"), mask=label_img > 0, transform=transform):
        out.setdefault(int(v), []).append(shape(geom))
    return [gpd.GeoSeries(p).union_all() if len(p) > 1 else p[0] for p in out.values()]


def plot_overlay(tile_ids, layers):
    """RGB tiles with polygon outlines. layers: {label: (GeoDataFrame, colour)}."""
    import matplotlib.pyplot as plt
    from rasterio.plot import plotting_extent

    from .tiles import load_tile

    fig, axes = plt.subplots(1, len(tile_ids), figsize=(7 * len(tile_ids), 7), squeeze=False)
    for ax, tid in zip(axes[0], tile_ids):
        a, t = load_tile(tid)
        ax.imshow(a[:3].transpose(1, 2, 0), extent=plotting_extent(a[0], t))
        for label, (g, colour) in layers.items():
            sub = g[g.tile_id == tid]
            if len(sub):
                sub.boundary.plot(ax=ax, color=colour, lw=0.8, label=f"{label} (n={len(sub)})")
        ax.legend(loc="lower right", fontsize=8)
        ax.set_title(tid, fontsize=10)
        ax.set_axis_off()
    plt.tight_layout()
    return fig


def save(crowns, method):
    out = OUTPUTS / "crowns" / f"{method}.gpkg"
    out.parent.mkdir(parents=True, exist_ok=True)
    crowns.to_file(out)
    return out


def load(method):
    return gpd.read_file(OUTPUTS / "crowns" / f"{method}.gpkg")


def tile_metrics(crowns, tiles):
    """Per-tile crowns/ha, % of tile covered by crowns, median crown area."""
    rows = []
    for t in tiles.itertuples():
        c = crowns[crowns.tile_id == t.tile_id]
        ha = t.geometry.area / 1e4
        cover = c.union_all().intersection(t.geometry).area if len(c) else 0.0
        rows.append(dict(tile_id=t.tile_id, site=t.site, forest_class=t.forest_class,
                         n_crowns=len(c), crowns_per_ha=len(c) / ha,
                         crown_cover_pct=100 * cover / t.geometry.area,
                         median_area_m2=c.area_m2.median() if len(c) else np.nan))
    return pd.DataFrame(rows)


def evaluate(pred, truth, iou_thr=0.5):
    """Greedy one-to-one IoU matching. Only tiles that have labels are scored."""
    pred = pred[pred.tile_id.isin(truth.tile_id)].reset_index(drop=True)
    truth = truth.reset_index(drop=True)
    pairs = gpd.sjoin(pred[["geometry"]], truth[["geometry"]], predicate="intersects")
    cand = []
    for i, j in zip(pairs.index, pairs["index_right"]):
        a, b = pred.geometry[i], truth.geometry[j]
        iou = a.intersection(b).area / a.union(b).area
        if iou >= iou_thr:
            cand.append((iou, i, j))
    used_p, used_t = set(), set()
    for iou, i, j in sorted(cand, reverse=True):
        if i not in used_p and j not in used_t:
            used_p.add(i)
            used_t.add(j)
    tp = len(used_p)
    precision = tp / len(pred) if len(pred) else 0.0
    recall = tp / len(truth) if len(truth) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if tp else 0.0
    return dict(tp=tp, fp=len(pred) - tp, fn=len(truth) - tp,
                precision=precision, recall=recall, f1=f1)


if __name__ == "__main__":
    from shapely.affinity import translate
    from shapely.geometry import Point

    truth = to_crowns([Point(x, 0).buffer(3) for x in range(0, 100, 10)], "truth", tile_id="t")
    assert evaluate(truth, truth)["f1"] == 1.0
    shifted = to_crowns([translate(g, 4) for g in truth.geometry], "shifted", tile_id="t")
    assert evaluate(shifted, truth)["f1"] < 1.0
    assert evaluate(to_crowns([], "none", tile_id="t"), truth)["f1"] == 0.0
    assert abs(truth.diameter_m.iloc[0] - 6) < 0.1
    print("crowns self-check ok")
