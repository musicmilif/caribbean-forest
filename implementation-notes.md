# Implementation notes

## Environment setup (steps run, in order)

```bash
# 0. ~/Projects/pyproject.toml declares caribbean-forest as a uv workspace member,
#    which would put the lock and venv in ~/Projects. Make this project its own workspace root:
printf '\n[tool.uv.workspace]\nmembers = []\n' >> pyproject.toml

# 1. uv 0.7.19 didn't know about Python 3.15, so upgrade uv (to 0.13.13)
uv self update

# 2. Install and pin Python 3.15 (resolved to 3.15.2)
uv python list 3.15 --all-versions
uv python install 3.15
uv python pin 3.15                # writes .python-version
#    then set requires-python = ">=3.15" in pyproject.toml

# 3. Runtime dependencies
uv add numpy pandas matplotlib rasterio geopandas pyogrio

# 4. Notebook tooling, as a dev group
uv add --dev jupyterlab ipykernel

# 5. Rebuild the venv on 3.15 and sync
rm -rf .venv && uv sync

# 6. .gitignore: data/, .venv/, __pycache__/, .ipynb_checkpoints/, cache/
```

### Update (2026-12-06): move to Python 3.13 and add the modelling stack

```bash
# 3.15 blocked the crown models: deepforest needs <3.15, scikit-image has no cp315 wheel
#    set requires-python = ">=3.13,<3.14" first, otherwise the pin is rejected
uv python pin 3.13
rm -rf .venv && uv sync
uv add scikit-image scipy opencv-python-headless torch torchvision segment-geospatial deepforest pycocotools fiona rtree
# detectron2 isn't on PyPI. Build it from git, with torch available at build time:
#   [tool.uv.extra-build-dependencies] detectron2 = ["torch==2.15.0", "setuptools", "wheel"]
uv add "detectron2 @ git+https://github.com/facebookresearch/detectron2.git" detectree2
uv add "setuptools<81"   # detectron2.model_zoo still imports pkg_resources (removed in setuptools 81+)
```
- `[build-system]` (hatchling) was added so `src/caribbean_forest/` installs into the venv and every notebook can `import caribbean_forest`.
- **Keep the torch pin in `extra-build-dependencies` equal to the runtime torch version.** detectron2's compiled extension is ABI-tied to the torch it was built against.

Run the notebooks with `uv run jupyter lab`, in this order: `00_prepare_cog` → `01_eda` → `02_crown_delineation/*` → `03_canopy_gaps` → `04_gps_summary`.

## Decisions and tradeoffs

- **Workspace root.** I didn't edit the parent `~/Projects/pyproject.toml`. Instead, the empty `[tool.uv.workspace]` in this project makes it self-contained, with its own `uv.lock` and `.venv`. The parent still lists `caribbean-forest` as a member. That's harmless here, but you can remove it from the parent if you want.
- **Python 3.15.** rasterio 1.5.2 (GDAL 3.12.2), geopandas 1.2.1 and pyogrio all install as wheels on 3.15. No system GDAL is needed.
- **Thumbnails** come from the 20 cm files using nearest-neighbour `out_shape` decimation. On 1-row striped files, GDAL then only decodes the rows it needs, so a full read isn't required. They're cached as `cache/*_thumb2000.npz` (gitignored).
- **Footprints** are vectorised from the decimated alpha band (~10–25 m cells). That's coarse, but good enough for clipping the ancillary layers. Use the full-res alpha if exact areas matter.
- **Colour stats** use 200k random valid pixels per site from the thumbnails, not the full data.
- **ExG (Excess Green)** is the RGB vegetation proxy, since there's no NIR band.
- **LCLUC class names are unknown.** The aux.xml files have no category table. The 0–254 range suggests GLAD GLCLUC, but that's unconfirmed, so **ask the stakeholder**.
- **Forest height layers are skipped** in the EDA, as CLAUDE.md instructs.
- **Buildings layer.** The `latitude`, `longitude` and `full_plus_code` columns are building centroids (Open Buildings style), not personal data. Only area and confidence are analysed.
- **Notebook generation.** `notebooks/01_eda.ipynb` was built and executed with `jupyter nbconvert --execute` (~47 s cold, faster once the thumbnails are cached). It's saved **with outputs**, which makes it ~7 MB. Run `jupyter nbconvert --clear-output` before committing if you don't want the images in git.
- **EDA findings worth checking:**
  - Valid pixels are ~24–26% of each raster bbox. The footprints are 4.2 km² (Cahuita) and 7.8 km² (Punta Uva–Manzanillo).
  - Almost no very dark pixels (brightness < 40) at thumbnail scale, so shadow-based gap detection may need local contrast rather than absolute thresholds.
  - In the Cahuita footprint, LCLUC code 250 rises from 19% (2000) to 36% (2025). Its meaning is unknown until the legend is confirmed.

---

## Feasibility of the three goals (2026-12-06)

| Goal | Verdict | What's missing |
|---|---|---|
| 1. Crown delineation and size | **Feasible.** detectree2 gives plausible crown outlines on all 18 sample tiles. | **Hand-labelled crowns**: accuracy is unmeasured until they exist. No height model, so touching crowns of similar colour can merge. |
| 2. Gaps ≥ 2 m | **Partly feasible.** Shadowed holes, pasture and clearings are found. | **Height data (DSM)** to tell real gaps from lower canopy; **labelled gaps**. The result depends on crown recall: ~50% of forest has no crown polygon, but only ~5–10% is flagged as gap. |
| 3. Metrics around GPS points | **Code ready; data missing.** Runs on synthetic points. | **Sloth GPS points** (with CRS, accuracy, timestamps). |

### Ask the stakeholder for
1. **Photogrammetry DSM / point cloud.** It's a by-product of making the orthomosaic, and the single biggest improvement for both goals.
2. **Labels** for the 18 tiles in `processed/sample_tiles/`, drawn into `labels/crowns.gpkg` and `labels/gaps.gpkg`. Instructions are in `00_prepare_cog.ipynb`.
3. Sloth GPS points.
4. ~~`puertoViejo-puntaCocles12cm.tif`~~ delivered 2026-12-12.
5. The LCLUC legend.
6. Flight date and time.

### Crown method comparison (18 sample tiles, 3 sites, no labels yet, so this is visual judgement)

| Method | Crowns | Crowns/ha | Cover % | Median area m² | Verdict |
|---|---|---|---|---|---|
| watershed | 2765 | 102 | 92 | 71 | Partitions all vegetation, so cover ≈ 100% by construction and it can't leave gaps. Boundaries are often arbitrary. Baseline only. |
| sam (vit_b) | 2105 | 77 | 43 | 31 | Good edges. Splits big crowns, keeps light roofs, skips star-shaped palms (roundness filter). |
| deepforest (patch 800) | 1166 | 43 | 40 | 77 (box) | Boxes only. At the default patch 400 it sees only crown fragments (median 12 m²); 800 fixes the scale. |
| **detectree2** | 1115 | 41 | 45 | 69 | **Best visually.** Smooth outlines, big emergents and palms included, houses and clearings ignored. Misses some shaded crowns. **Default for notebooks 03/04.** |

DeepForest at patch 800 and detectree2 agree closely on count (~42/ha) and cover (~40–45%), which is mild evidence that both are near the true top-canopy crown count.

### Decisions and fixes made along the way
- **Demo area = 18 sample tiles** (123 m, 2 per site × forest class). Full-site runs weren't done. Rough CPU estimate for detectree2: ~55 s per tile, so ~4 h for Cahuita and ~7 h for Punta Uva.
- **COG**: 512 px blocks plus overviews in `processed/` (~1.9 GB total). Random crop reads fell from 0.4–0.9 s to 0.02 s.
- **detectree2 chips**: the tutorial setting (40 m chips + 30 m buffer) only produced 1 chip per 123 m tile, so the tiles' edges were never predicted. The fix reads 30 m of real surrounding imagery from the COG; that gives 25 chips per tile.
- **detectree2 `predict_on_data`** defaults `out_folder` to a relative `predictions/` path, so it's now passed explicitly. `setup_cfg(out_dir=...)` keeps `train_outputs/` in `cache/`.
- **Gaps**: three image cues are combined (locally dark, smooth, ExG < 0.05). The ExG cue was added after the felled-tree clearing was missed. The ≥ 2 m width is enforced twice: a 1 m-radius opening, then `buffer(-1 m)` must not be empty (asserted).
- **Known gap false positive**: a house roof that isn't in the buildings layer. That layer (Open Buildings style) misses some houses.
- **GPS summary**: counts a crown or gap when its centroid is in the buffer; cover % is clipped area. Densities divide by the *mapped* part of the buffer, and `mapped_frac` is reported.
- **SAM runs on CPU**; MPS wasn't tried. With `vit_b`, it takes ~1 min per tile.
- **Shared code is in `src/caribbean_forest/`**: `io`, `tiles`, `crowns` (schema, `evaluate`, overlay plot) and `gps`. `crowns.py` and `gps.py` have `__main__` self-checks (`uv run python -m caribbean_forest.crowns`).
- **Label templates are never overwritten**, and `00` reuses `processed/sample_tiles/index.gpkg` once it exists, so the stakeholder's labels always match the tiles.

## Third site: Puerto Viejo – Punta Cocles (2026-12-12)

- **Delivered:** `puertoViejo-puntaCocles12cm.tif`, 72219 × 37848 px at 0.12 m, EPSG:5367, striped, no overviews, **no 20 cm copy**. COG conversion took 154 s (1.19 GB); crop reads 0.79 s → 0.03 s.
- **Different alpha convention.** Background is RGBA (240, 240, 240, 240) and edges are feathered with alpha 241–254; the other sites use 0/255. `alpha > 0` therefore marked the whole 39 km² bbox as valid. Fix: `io.valid(rgba)` = `alpha == 255`, now used everywhere (footprint, tile selection, EDA, watershed, gaps). Identical results for the old sites. Real footprint: 6.5 km².
- **Tiles appended, not reselected.** `00_prepare_cog` adds tiles only for sites missing from `index.gpkg` (`select_tiles(only_sites=...)`), so the original 12 tiles, any labels drawn on them and the SAM/detectree2 caches stay valid. RNG is now seeded per site (`crc32(site)`), so adding a site never reshuffles another site's tiles.
- The 6 new tiles were picked before the alpha fix, but all are 100% valid under `alpha == 255`, so they were kept.
- **Thumbnails / footprint** for a 12 cm-only site come from its COG (`io.best_source`), not the 930 MB striped original. EDA crops now also read from the COGs.
- Results on the new site (6 tiles): detectree2 304 crowns, SAM 547, DeepForest 374, watershed 914; 171 gaps. Per-method averages over all 18 tiles are in the comparison table above.
- Full-site detectree2 estimate for Puerto Viejo (6.5 km² ≈ 430 tiles): ~6.5 h on CPU.
