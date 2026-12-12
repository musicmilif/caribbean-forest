# caribbean-forest

Tree-crown delineation from RGB drone orthomosaics of lowland Caribbean forest in Talamanca, Costa Rica. This is a volunteer data-science project for a sloth conservation organisation.

## Goals

| # | Goal | Status |
|---|---|---|
| 1 | Delineate individual **top-canopy crowns** and measure their size | ✅ Works on the sample tiles (detectree2). ⏳ Accuracy can't be measured until labels arrive. |
| 2 | Detect **canopy gaps ≥ 2 m** across | 🟡 Partly. Without height data, real gaps can't be told apart from lower canopy. |
| 3 | Summarise the crown layer around **sloth GPS points** | 🟡 Code works on synthetic points. ⏳ Waiting for the GPS data. |

**Constraints:** RGB only (no NIR), and no usable canopy height model. Crowns have to be found from colour and texture.

**Valid pixels** are `alpha == 255` (`io.valid`). Puerto Viejo has no 0/255 mask: its background is RGBA (240, 240, 240, 240).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and macOS or Linux. Python 3.13 is pinned in `.python-version`.

```bash
uv sync                 # installs everything, including detectron2 built from git (takes a few minutes)
uv run jupyter lab
```

Put the input data in `data/` (it isn't in git):

```
data/FOTOS AREAS/*.tif   orthomosaics: EPSG:5367, RGBA. 3 sites: Cahuita and Punta Uva–Manzanillo
                         (12 cm + 20 cm), Puerto Viejo–Punta Cocles (12 cm only)
data/USO_SUELO/...       forest cover, mature forest, deforestation, buildings, land cover (EPSG:4326)
```

## Notebooks (run in this order)

| Notebook | What it does |
|---|---|
| `00_prepare_cog.ipynb` | Converts the orthomosaics to Cloud-Optimized GeoTIFF in `processed/`, then exports 18 sample tiles (3 sites × 3 forest classes × 2) and empty label templates. Tiles for a newly delivered site are appended; existing tiles are never reshuffled. |
| `01_eda.ipynb` | Inventory, colour statistics, ancillary layers and land cover inside each surveyed area. |
| `02_crown_delineation/01_watershed` | Classical baseline: brightness markers and watershed. |
| `02_crown_delineation/02_sam` | Segment Anything (samgeo, `vit_b`), with filters for area, greenness (ExG) and roundness. |
| `02_crown_delineation/03_deepforest` | Pretrained DeepForest, which outputs boxes. Includes a patch-size sweep. |
| `02_crown_delineation/04_detectree2` | Pretrained tropical Mask R-CNN. **This is the default crown layer.** |
| `03_canopy_gaps.ipynb` | Forest minus crowns, filtered by dark, smooth and non-vegetation cues, keeping gaps ≥ 2 m wide. |
| `04_gps_summary.ipynb` | Metrics within 10, 25 and 50 m buffers. Set `GPS_PATH` once the real data arrives. |

Each crown notebook writes `outputs/crowns/<method>.gpkg`, all with the same columns: `method, tile_id, forest_class, score, area_m2, diameter_m`. You can therefore switch the crown method used by notebooks 03 and 04 by changing `CROWN_METHOD`.

By default every model runs on the 18 sample tiles. Running detectree2 on a whole site takes several hours on CPU.

## Layout

```
src/caribbean_forest/   shared code: io (paths, raster I/O), tiles, crowns (schema, evaluation), gps
notebooks/              the notebooks above
processed/              COGs and sample tiles      (gitignored)
labels/                 stakeholder labels         (gitignored)
outputs/                crown and gap GeoPackages  (gitignored; may hold sensitive sloth locations)
cache/                  model weights, thumbnails  (gitignored)
docs/                   reference papers
```

Self-checks for the shared code:

```bash
uv run python -m caribbean_forest.crowns
uv run python -m caribbean_forest.gps
```

## Needed from the stakeholder

1. **Height model (DSM or point cloud) from the photogrammetry software.** It's normally produced alongside the orthomosaic, and it's the biggest single improvement available for crowns and gaps.
2. **Labelled crowns and gaps** for the 18 tiles in `processed/sample_tiles/`, drawn into `labels/crowns.gpkg` and `labels/gaps.gpkg`. Instructions are in `00_prepare_cog.ipynb`. The evaluation cells run automatically once these exist.
3. Sloth GPS points (CRS, accuracy, timestamps).
4. The legend for the land-cover (LCLUC) rasters.
5. The flight date and time.


## More detail

`implementation-notes.md` has the setup history, the method comparison, design decisions and known issues.
