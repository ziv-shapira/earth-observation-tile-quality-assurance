# Earth observation tile quality assurance

[![tests](https://github.com/ziv-shapira/earth-observation-tile-quality-assurance/actions/workflows/tests.yml/badge.svg)](https://github.com/ziv-shapira/earth-observation-tile-quality-assurance/actions/workflows/tests.yml)

Clouds, gaps and misplaced tiles quietly spoil maps and machine learning models. This tool checks a folder of satellite tiles before they are used. Each tile gets `PASS`, `WARN` or `FAIL`, with the reason, a pixel mask and a record of how the verdict was reached.

![Report for a sample batch: each tile's image, the flagged areas, the verdict and the reason](docs/report.png)

*The report for the built-in sample batch. The tiles are simulated.*

The command is called `eoqa`, short for Earth observation quality assurance. It reads NASA [HLS v2.0](https://hls.gsfc.nasa.gov/products-description/) tiles, from Sentinel-2 (S30) and Landsat (L30), with one GeoTIFF per layer.

The [product requirements](docs/prd.md) cover the users, scope, rules, targets and what is not built yet.

## Try it

You need Python 3.11 or later. No data or account is needed. In PowerShell:

```powershell
git clone https://github.com/ziv-shapira/earth-observation-tile-quality-assurance.git
cd earth-observation-tile-quality-assurance
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\eoqa sample data\sample
.venv\Scripts\eoqa check data\sample --policy policies\default.toml --out out\sample
```

On macOS or Linux, use `.venv/bin/` and forward slashes.

Then open `out\sample\report.html`. Four of the six sample tiles are bad on purpose, so the check exits with code 1.

## What it checks

| Rule | Checks | `WARN` above | `FAIL` above | Percentage of |
| --- | --- | --- | --- | --- |
| R1 | Layers present, readable, right type and product version | | | |
| R2 | UTM zone matches the tile ID, 30 m grid, all layers aligned | | | |
| R3 | Missing pixels | 5% | 30%, or 90% for Landsat | All pixels |
| R4 | Impossible reflectance | 0.1% | 1% | Clear pixels |
| R5 | Saturated pixels | 0.5% | 5% | Non-missing pixels |
| R6 | Cloud and cloud shadow | 20% | 60% | Non-missing pixels |
| R7 | Duplicates within the batch | | | |
| R9 | Season: greenness outside its usual range for the time of year. Optional | 10% | Never | Vegetated land |
| R10 | Stripes: bands of 1 to 5 rows or columns brighter or darker than the land on both sides | 2% | Never | Rows or columns |
| R11 | Zeros in every band, not marked as missing | 0.1% | 5% | All pixels |
| R12 | Zeros in some bands only, in solid patches of at least 3 x 3 pixels | 0.1% | 5% | All pixels |

Landsat's path often covers only part of a tile, so its partly covered tiles go to a person, and only nearly empty ones are blocked.

There is no R8 yet: the number is reserved for a check that a tile has not shifted against earlier ones.

The most severe result sets the verdict. The limits live in [`policies/default.toml`](policies/default.toml).

### Compare with earlier years

R9 needs a folder of tiles of the same place from earlier years. To try it, first download the real tiles with both `fetch_tiles.py` commands under [Develop](#develop), then run:

```powershell
.venv\Scripts\eoqa check data\real --policy policies\default.toml --out out\season --baseline data\earlier
```

For each pixel it takes the range of greenness (NDVI) seen within 20 days of the same date, in at least three earlier years. It then flags vegetated land that is well outside that range, in patches of at least 3 x 3 pixels (90 m). Land counts as vegetated if its greenness reaches 0.3 in this tile or in an earlier one. Use several tiles per year, because clouds hide part of each one. Only the red, near-infrared and `Fmask` files are needed. Without `--baseline`, R9 is recorded as `NOT_RUN` and does not change the verdict.

Floods, fires and harvests are real change, not bad data, so R9 only asks a person to look. On real tiles, it picked out [individual fields that had changed](docs/season.md).

## What you get

| Path | Content |
| --- | --- |
| `report.html` | One page with every tile's image, mask, verdict and reasons. It needs no other files. |
| `records/<granule>.json` | Verdict, measured values and limits, input hashes, policy and rules versions |
| `masks/<granule>_reasons.tif` | One bit per reason, on the tile's own grid; the record's `mask_bits` names them |
| `summary.geojson` | Footprint and verdict of every tile |

If the same granule ID appears twice in a batch, the second record is named `<granule>__2`.

Exit codes let a pipeline stop on a bad batch: `0` no tile failed, `1` at least one failed, `2` the run could not start. `WARN` does not block.

## On real tiles

**All the rules except R9,** on four real tiles from one area, gave one `PASS`, two `WARN` and one `FAIL`, with no false stripe alarms. The first run showed that the missing-pixel limit was too strict for Landsat, so Landsat now has its own. See the [pictures and findings](docs/real-tiles.md).

**R9, the seasonal check,** ran on six real tiles from three areas: a dry area, French farmland and Italian farmland. All passed, with 3 to 8% of the vegetated land flagged. Only the Italian tile was new to the final version of the rule. In a separate test with [planted damage](docs/season.md#planted-damage), R9 caught large, severe damage and missed small or mild damage. See the [seasonal results](docs/season.md).

## Accuracy on simulated tiles

Measured on 700 newly simulated tiles, with rules, limits and defects fixed before the run. The run used rules `0.8.0`. R9 is not part of this test.

| Tiles | Flagged by this tool | Flagged by a 20% cloud filter |
| --- | --- | --- |
| 400 with defects the rules target | 349 (87%) | 25 (6%) |
| 100 with defects no rule targets yet | 1 (1%) | 0 |
| 200 good tiles | 32 (16%), all `WARN` | 0 |

- **Added after earlier runs:** R10 for stripes, R11 for zero-filled gaps and R12 for zeros in one band only. On new tiles they caught all 25 regular stripe patterns, 20 of 25 irregular ones, all 25 zero-filled gaps and all 25 large gaps in one band.
- **Small gaps in one band:** R12 caught 14 of 25. The 11 it missed were all below its 0.1% limit.
- **Weak spot:** R10 does not see stripes wider than 5 lines. It missed all 10 of those. Allowing wider bands flagged good tiles during development.
- **Other misses:** 22 mild gaps, impossible values and saturation, below the `WARN` limits, and 8 stripe patterns up to 5 lines wide.
- **Blind spots:** cloud missing from the cloud mask, shifted bands, wrong brightness and swapped bands. The one tile caught here was flagged for stripes, by luck.
- **False alarms:** all 32 were cloudy but usable tiles, where cloud plus shadow passed 20%. None was blocked.

This is not real-world accuracy: the tiles and the mix of defects are artificial. See the [full results and method](docs/accuracy.md).

## Design decisions

- **Fixed rules, not a model.** Every verdict can be traced to a measured value and a limit, and a rerun gives the same answer.
- **Cheap checks first.** A tile that fails R1 or R2 is blocked before its pixels are read. It has no mask and scores 0.
- **The score never sets the verdict.** It is the share of usable pixels, for ranking tiles. A tile can score well and still fail.
- **A check that could not run is not a pass.** If the policy requires it, the tile gets at least `WARN`.
- **UTM is recognised by its parameters.** A file can describe UTM without a standard code, and a lookup can then return an unrelated one.
- **The policy file is hashed into every record,** so a verdict can be tied to the exact limits behind it.

## Limits

- **Few real tiles so far:** four for the other rules and six for R9, one of them in both. The accuracy test uses simulated tiles.
- **The thresholds are starting proposals.** They are not calibrated on labelled tiles, so there is no real-world accuracy figure yet.
- R6 trusts the cloud mask that comes with HLS, so it inherits that mask's mistakes. Its bits follow [NASA's HLS tutorial](https://github.com/nasa/HLS-Data-Resources/blob/main/python/tutorials/HLS_Tutorial.ipynb).
- R6 does not count pixels next to cloud or shadow. Add bit 2 to `cloud_bits` for a stricter check.
- **R9 only notices large damage.** In copies of two real tiles, it warned when severe planted damage covered 10 to 20% of the land, but never at 5%. It misses most mild loss and anything smaller than about 90 m. Its 10% limit is still a guess.
- R12 misses lost lines that are only one or two pixels wide. It ignores scattered zeros because real tiles have them over dark water, on up to 1.5% of a tile.
- Percentages cover the whole tile, not an area of interest.
- There is no review screen, API or webhook yet. `WARN` tiles are reviewed in the HTML report, and decisions are not saved.

## Related tools

- [oxigeo-qc](https://docs.rs/crate/oxigeo-qc): general raster checks in Rust.
- [OmniCloudMask](https://omnicloudmask.readthedocs.io/en/latest/index.html): cloud and shadow detection with deep learning.
- [rio-cogeo](https://pypi.org/project/rio-cogeo/): validates Cloud Optimized GeoTIFF files.

## Develop

```powershell
.venv\Scripts\python -m pytest -n 4
.venv\Scripts\ruff check .
```

- `.venv\Scripts\eoqa simulate data\simulated` writes two full-size simulated tiles. Expect `PASS` for S30, and `WARN` for L30, which has an empty corner.
- `.venv\Scripts\python scripts\evaluate.py` repeats the accuracy test. It takes several minutes.
- `.venv\Scripts\python scripts\fetch_tiles.py` downloads four real tiles, about 560 MB. With `--earlier` it downloads ten tiles from earlier years, about 540 MB. It needs no account.
- `.venv\Scripts\python scripts\season_damage.py` plants damage in copies of real tiles and runs R9 on them. It does not download the French and Italian tiles it was used on. [season.md](docs/season.md#repeat-it) lists them, with the full commands.

## Licence

The code and text are under the [Apache 2.0](LICENSE) licence. Copyright 2026 Ziv Shapira.

That does not cover the satellite data. The tiles behind the pictures in [real-tiles.md](docs/real-tiles.md) and [season.md](docs/season.md) are NASA's HLS v2.0, made from Landsat data (USGS and NASA) and Sentinel-2 data (European Union and ESA). The pictures contain modified Copernicus Sentinel data 2022, 2023, 2025 and 2026. NASA, USGS and ESA do not endorse this project.
