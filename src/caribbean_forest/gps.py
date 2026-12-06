"""Crown-layer metrics in a buffer around GPS points (goal 3)."""
import numpy as np
import pandas as pd


def summarise(points, crowns, gaps, mapped, radius_m):
    """One row per point. Densities use only the part of the buffer that was actually mapped.

    points/crowns/gaps: GeoDataFrames in the same metric CRS.
    mapped: geometry of the area where crowns/gaps were delineated.
    A crown or gap counts towards a buffer when its centroid falls inside it.
    """
    c_cent, g_cent = crowns.centroid, gaps.centroid
    rows = []
    for pid, p in points.geometry.items():
        b = p.buffer(radius_m)
        m = b.intersection(mapped).area
        c = crowns.iloc[crowns.sindex.query(b)]
        c_in = c[c_cent.loc[c.index].within(b)]
        g = gaps.iloc[gaps.sindex.query(b)]
        g_in = g[g_cent.loc[g.index].within(b)]
        cover = c.geometry.intersection(b).union_all().area if len(c) else 0.0
        gap_area = g.geometry.intersection(b).area.sum() if len(g) else 0.0
        rows.append(dict(
            point=pid, radius_m=radius_m, mapped_frac=m / b.area,
            n_crowns=len(c_in),
            crowns_per_ha=len(c_in) / (m / 1e4) if m else np.nan,
            median_crown_m2=c_in.area_m2.median() if len(c_in) else np.nan,
            crown_cover_pct=100 * cover / m if m else np.nan,
            n_gaps=len(g_in),
            gap_pct=100 * gap_area / m if m else np.nan,
        ))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    import geopandas as gpd
    from shapely.geometry import Point, box

    crowns = gpd.GeoDataFrame({"area_m2": [np.pi] * 10},
                              geometry=[Point(x, 0).buffer(1) for x in range(0, 100, 10)], crs=5367)
    gaps = gpd.GeoDataFrame(geometry=[box(-1, 5, 1, 7)], crs=5367)
    pts = gpd.GeoDataFrame(geometry=[Point(0, 0)], crs=5367)
    s = summarise(pts, crowns, gaps, box(-1000, -1000, 1000, 1000), radius_m=25).iloc[0]
    assert s.n_crowns == 3, s  # crowns at x=0, 10, 20
    assert s.n_gaps == 1 and abs(s.mapped_frac - 1) < 1e-9
    half = summarise(pts, crowns, gaps, box(0, -1000, 1000, 1000), radius_m=25).iloc[0]
    assert abs(half.mapped_frac - 0.5) < 0.01
    print("gps self-check ok")
