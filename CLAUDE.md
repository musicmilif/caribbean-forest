# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Volunteer data-science project for a sloth conservation organisation: tree-crown delineation from RGB drone orthomosaics of lowland Caribbean forest in Talamanca, Costa Rica.

Goals, in priority order:
1. **Detect and delineate individual crowns in the top canopy layer**, and measure their size, to quantify canopy density. Nothing below the top layer is visible.
2. **Detect canopy gaps** in the top layer, minimum ~2 m across (~17 px at 12 cm).
3. Later: summarise crown-layer metrics around GPS points (e.g. sloth locations).

Constraints that rule out the usual methods:
- **RGB only.** No NIR, so no NDVI.
- **No usable height model.** The 30 m forest-height rasters badly underestimate canopy height (the stakeholder checked this), and there is no CHM/DSM at drone resolution. Watershed-on-CHM and similar LiDAR methods won't work. Crowns have to come from colour and texture.

Reference papers in `docs/`: DeepForest (Weinstein 2020), Detectree2 / Mask R-CNN (Ball 2023), plus two review papers (Zheng 2023, Zhao 2023).

## Environment

- Python ≥3.11, managed with **uv** (`uv add <pkg>`, `uv run python main.py`). `pyproject.toml` has no dependencies yet, and `main.py` is still the uv placeholder. There are no tests, linting or build steps yet.
- GDAL CLI tools (`gdalinfo`, `ogrinfo`) are **not installed**. To inspect data, use rasterio/pyogrio: `uv run --no-project --with rasterio --with pyogrio python script.py`.
- The git root is `~/Projects`, a parent directory that holds many unrelated projects, not this folder. **Never commit `data/`** (several GB of GeoTIFFs). Add a `.gitignore` before the first commit.

## Data (`data/`, read-only inputs)

### Orthomosaics: `data/FOTOS AREAS/` (the path contains a space, so quote it)

| File | Res | Size (px) | Notes |
|---|---|---|---|
| `cahuita12cm.tif` | 0.12 m | 36955 × 33802 | nodata=0; only ~23% of pixels are valid |
| `cahuita20cm.tif` | 0.20 m | 22173 × 20281 | downsampled copy |
| `puntaUva-Manzanillo12cm.tif` | 0.12 m | 80555 × 25570 | **no nodata value set**, so mask with band 4 |
| `puntaUva-Manzanillo20cm.tif` | 0.20 m | 48339 × 15344 | no nodata value set |
| `puertoViejo-puntaCocles12cm.tif` | 0.12 m | 72219 × 37848 | delivered 2026-12-12; no nodata; background is RGBA (240,240,240,240), so **valid = alpha == 255** (`io.valid`); **no 20 cm copy** |

All orthomosaics share these properties:
- **EPSG:5367** (CR05 / CRTM05, metres)
- 4-band uint8 RGBA, where band 4 is the alpha mask (0/255, except Puerto Viejo: 240 = background, 255 = valid)
- deflate compression
- **striped layout (1-row blocks) with no overviews**, so random windowed reads are very slow. Before tiling or training, convert each file once to a tiled COG with overviews and write the result outside `data/`.

### Ancillary GIS: `data/USO_SUELO/`

Every ancillary layer is in **EPSG:4326**. Reproject it to EPSG:5367 before overlaying it on the orthomosaics.

| Layer | Path | Format and contents |
|---|---|---|
| Forest cover 2025 | `BOSQUE/cobertura_forestal_2025.gpkg` | MultiPolygon with field `Clase` |
| Mature forest | `BOSQUE/Bosque_maduro.gpkg` | MultiPolygon with field `Clase` |
| Deforestation 2001–2024 | `DEFORESTACION_2000_2024/Deforestacion_2001_2024.gpkg` | Polygon with field `DN` |
| Buildings | `URBANO/urbano_talamanca.gpkg` | Building footprints with fields `area_in_meters` and `confidence` |
| Land cover 2000–2025 | `USO_SUELO_2000_2025/Talamanca_LCLUC_<year>.tif` | ~30 m resolution, nodata=255. The 2010 file is int16; the other years are uint8. |
| Forest height 2000 and 2020 | `ALTURA_BOSQUE/` | 0.00025° (~30 m) uint8. **Unreliable; don't use it for crown work.** |

The forest masks are useful for limiting crown detection to forest and for stratifying results (mature vs other forest). The building layer helps exclude non-forest false positives.
