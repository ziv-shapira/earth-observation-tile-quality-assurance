# Earth observation tile quality assurance

[![tests](https://github.com/ziv-shapira/earth-observation-tile-quality-assurance/actions/workflows/tests.yml/badge.svg)](https://github.com/ziv-shapira/earth-observation-tile-quality-assurance/actions/workflows/tests.yml)

Clouds, gaps and misplaced tiles quietly spoil maps and machine learning models. This tool checks a folder of satellite tiles before they are used. Each tile gets `PASS`, `WARN` or `FAIL`, with the reason, a pixel mask and a record of how the verdict was reached.

![Report for a sample batch: each tile's image, the flagged areas, the verdict and the reason](docs/report.png)

*The report for the built-in sample batch. The tiles are simulated. [Open the live report](https://ziv-shapira.github.io/earth-observation-tile-quality-assurance/).*

The command is called `eoqa`, short for Earth observation quality assurance. It reads NASA [HLS v2.0](https://hls.gsfc.nasa.gov/products-description/) tiles, from Sentinel-2 (S30) and Landsat (L30), with one GeoTIFF per layer.

The [product requirements](docs/prd.md) cover the users, scope, rules, targets and what is not built yet.

## Try it

**In the browser:** [open the sample report](https://ziv-shapira.github.io/earth-observation-tile-quality-assurance/). Nothing to install.

**On your computer:** you need Python 3.11 or later, and about 200 MB of space. No Git, data or account is needed. In PowerShell:

```powershell
python -m venv eoqa-env
eoqa-env\Scripts\python -m pip install https://github.com/ziv-shapira/earth-observation-tile-quality-assurance/archive/refs/heads/main.zip
eoqa-env\Scripts\eoqa demo
```

On macOS or Linux, use `eoqa-env/bin/` instead of `eoqa-env\Scripts\`.

The demo makes six small simulated tiles, checks them and opens the report. Four are bad on purpose. Everything it writes goes into `out\demo`.

## Check your own tiles

```powershell
eoqa-env\Scripts\eoqa check path\to\tiles
```

- **Which files:** HLS v2.0 tiles with their original names, such as `HLS.S30.T36RXV.2026296T082011.v2.0.B04.tif`. Subfolders are searched too.
- **Which layers:** `Fmask` and six bands: `B02`, `B03`, `B04`, `B8A`, `B11`, `B12` for S30, or `B02` to `B07` for L30. Without the four angle layers (`SZA`, `SAA`, `VZA`, `VAA`), a tile gets at least `WARN`.
- **Where to get them:** [NASA Earthdata Search](https://search.earthdata.nasa.gov/) needs a free account. To get four real tiles without one, use `fetch_tiles.py` under [Develop](#develop).
- **Where results go:** `out\<folder name>`, or a new numbered folder if that one is in use. Choose another with `--out`.
- **Your own limits:** copy [`default.toml`](src/eoqa/policies/default.toml), change it and pass it with `--policy`.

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
| R8 | Shift: how far the image has moved against earlier tiles. Optional | 0.5 pixels | 1 pixel | Not a percentage |
| R9 | Season: greenness outside its usual range for the time of year. Optional | 10% | Never | Vegetated land |
| R10 | Stripes: bands of 1 to 5 rows or columns brighter or darker than the land on both sides | 2% | Never | Rows or columns |
| R11 | Zeros in every band, not marked as missing | 0.1% | 5% | All pixels |
| R12 | Zeros in some bands only, in solid patches of at least 3 x 3 pixels | 0.1% | 5% | All pixels |
| R13 | Band order: brightness of the bands in an order that land rarely has, as when two files are swapped | 50% | Never | Clear land |
| R14 | Single strip: one long strip, straight or slightly tilted, darker or brighter than the land on both sides | 60% | Never | Agreement along the strip's edges |

Landsat's path often covers only part of a tile, so its partly covered tiles go to a person, and only nearly empty ones are blocked.

The most severe result sets the verdict. The limits live in [`default.toml`](src/eoqa/policies/default.toml).

### Compare with earlier tiles

R8 and R9 need a folder of earlier tiles of the same place. To try them, first download the real tiles with both `fetch_tiles.py` commands under [Develop](#develop), then run:

```powershell
.venv\Scripts\eoqa check data\real --out out\season --baseline data\earlier
```

**R8, shift,** lines up edges that stay put, such as roads and field borders, with up to five earlier tiles from any time of year. It needs at least three.

**R9, season,** looks at each pixel. It takes the range of greenness (NDVI) seen within 20 days of the same date, in at least three earlier years. It then flags vegetated land that is well outside that range, in patches of at least 3 x 3 pixels (90 m). Land counts as vegetated if its greenness reaches 0.3 in this tile or in an earlier one. Use several tiles per year, because clouds hide part of each one. For both rules, only the red, near-infrared and `Fmask` files are needed. Without `--baseline`, they are recorded as `NOT_RUN` and do not change the verdict.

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

**All the rules except R8 and R9,** on four real tiles from one area, gave one `PASS`, two `WARN` and one `FAIL`, with no false stripe alarms. The first run showed that the missing-pixel limit was too strict for Landsat, so Landsat now has its own. See the [pictures and findings](docs/real-tiles.md).

**R9, the seasonal check,** ran on six real tiles from three areas: a dry area, French farmland and Italian farmland. All passed, with 3 to 8% of the vegetated land flagged. Only the Italian tile was new to the final version of the rule. In a separate test with [planted damage](docs/season.md#planted-damage), R9 caught large, severe damage and missed small or mild damage. See the [seasonal results](docs/season.md).

**R8, the shift check,** judged 16 real tiles from the same three areas and flagged none. In copies moved on purpose, it blocked all 20 that were moved by 1.1 pixels or more. See the [shift results](docs/shift.md).

## Accuracy on simulated tiles

Measured on 725 newly simulated tiles, with rules, limits and defects fixed before the run. The run used rules `0.11.0`. R8 and R9 are not part of this test.

| Tiles | Flagged by this tool | Flagged by a 20% cloud filter |
| --- | --- | --- |
| 450 with defects the rules target | 384 (85%) | 25 (6%) |
| 75 with defects no rule targets yet | 1 (1%) | 0 |
| 200 good tiles | 33 (16%), all `WARN` | 2 (1%) |

- **Added after earlier runs:** R10 for stripes, R11 for zero-filled gaps, R12 for zeros in one band only, R13 for swapped bands and R14 for single strips. On new tiles they caught all 25 regular stripe patterns, 18 of 25 irregular ones, all 25 zero-filled gaps, all 25 large gaps in one band and 21 of 25 swaps. Swaps are easier to see on simulated land than on [real land](docs/real-tiles.md).
- **Single strips:** R14 caught only 8 of 25. It does better on [real tiles](docs/strips.md), which are much larger.
- **Small gaps in one band:** R12 caught 9 of 25. The 16 it missed were all below its 0.1% limit.
- **Weak spot:** R10 does not see stripes wider than 5 lines. Allowing wider bands flagged good tiles during development. R14 makes up for some of it: 6 of 18 such tiles were caught.
- **Other misses:** 9 mild cases of impossible values and saturation, below the `WARN` limits, 8 stripe patterns up to 5 lines wide, and 4 swaps of the green and second shortwave bands.
- **Blind spots:** cloud missing from the cloud mask, shifted bands (unless R8 has earlier tiles to compare with) and wrong brightness across a whole band. The one tile caught here had unmarked cloud, and R14 took it for a strip.
- **False alarms:** all 33 were cloudy but usable tiles, where cloud plus shadow passed 20%. None was blocked.

This is not real-world accuracy: the tiles and the mix of defects are artificial. See the [full results and method](docs/accuracy.md).

## Graphics card images

The same repository holds a second, newer tool. `gpuqa` compares images drawn by graphics cards with correct ones, to find faults that people barely notice. It is a first version, not yet tested on faulty hardware. See [how to use it and the test results](docs/graphics.md).

## Design decisions

- **Fixed rules, not a model.** Every verdict can be traced to a measured value and a limit, and a rerun gives the same answer.
- **Cheap checks first.** A tile that fails R1 or R2 is blocked before its pixels are read. It has no mask and scores 0.
- **The score never sets the verdict.** It is the share of usable pixels, for ranking tiles. A tile can score well and still fail.
- **A check that could not run is not a pass.** If the policy requires it, the tile gets at least `WARN`.
- **UTM is recognised by its parameters.** A file can describe UTM without a standard code, and a lookup can then return an unrelated one.
- **The policy file is hashed into every record,** so a verdict can be tied to the exact limits behind it.

## Limits

- **Few real tiles so far:** four for most rules, six for R9 and 16 for R8, with some overlap. The accuracy test uses simulated tiles.
- **The thresholds are starting proposals.** They are not calibrated on labelled tiles, so there is no real-world accuracy figure yet.
- R6 trusts the cloud mask that comes with HLS, so it inherits that mask's mistakes. Its bits follow [NASA's HLS tutorial](https://github.com/nasa/HLS-Data-Resources/blob/main/python/tutorials/HLS_Tutorial.ipynb).
- R6 does not count pixels next to cloud or shadow. Add bit 2 to `cloud_bits` for a stricter check.
- R8 checks only the red and near-infrared bands, and often cannot judge cloudy tiles.
- **R9 only notices large damage.** In copies of two real tiles, it warned when severe planted damage covered 10 to 20% of the land, but never at 5%. It misses most mild loss and anything smaller than about 90 m. Its 10% limit is still a guess.
- **R13 misses some swaps on real land.** It caught 51 of 60 swaps on four real tiles from the dry area it was designed on, and 14 of 15 on one new tile of French farmland. Every miss involved the second shortwave band. The reason lists every pair that would explain the problem: one or two on these tiles, always including the right one. It cannot judge tiles that are nearly all water, snow or cloud. See the [details](docs/real-tiles.md).
- **R14 misses faint strips over farmland,** above all in the red band. On Italian farmland it caught 12 of 14 planted strips in near infrared but 2 of 18 in red, with no false alarms on seven good tiles. See the [strip test](docs/strips.md).
- R12 misses lost lines that are only one or two pixels wide. It ignores scattered zeros because real tiles have them over dark water, on up to 1.5% of a tile.
- Percentages cover the whole tile, not an area of interest.
- There is no review screen, API or webhook yet. `WARN` tiles are reviewed in the HTML report, and decisions are not saved.

## Related tools

- [oxigeo-qc](https://docs.rs/crate/oxigeo-qc): general raster checks in Rust.
- [OmniCloudMask](https://omnicloudmask.readthedocs.io/en/latest/index.html): cloud and shadow detection with deep learning.
- [rio-cogeo](https://pypi.org/project/rio-cogeo/): validates Cloud Optimized GeoTIFF files.

## Develop

| Package in `src` | Holds |
| --- | --- |
| `imageqa` | The shared core: verdicts, policy files, records and the report page |
| `eoqa` | Satellite tiles |
| `gpuqa` | Graphics card images |

The core does not know the two tools, and they do not use each other's code. A test checks this.

```powershell
git clone https://github.com/ziv-shapira/earth-observation-tile-quality-assurance.git
cd earth-observation-tile-quality-assurance
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest -n 4
.venv\Scripts\ruff check .
```

- `.venv\Scripts\eoqa simulate data\simulated` writes two full-size simulated tiles. Expect `PASS` for S30, and `WARN` for L30, which has an empty corner.
- `.venv\Scripts\eoqa sample data\sample` writes the six demo tiles without checking them.
- `.venv\Scripts\python scripts\sample_page.py` rebuilds the online sample report, `docs/index.html`.
- `.venv\Scripts\python scripts\evaluate.py` repeats the accuracy test. It takes several minutes.
- `.venv\Scripts\python scripts\fetch_tiles.py` downloads four real tiles, about 560 MB. With `--earlier` it downloads ten tiles from earlier years, about 540 MB. It needs no account.
- `.venv\Scripts\python scripts\swap_test.py data\real 2026296` swaps every pair of bands of a real tile in turn and runs R13.
- `.venv\Scripts\python scripts\strip_test.py data\real 2026296 out\strips` plants single faulty strips in copies of a real tile. It takes about 20 minutes.
- `.venv\Scripts\python scripts\season_damage.py` plants damage in copies of real tiles and runs R9 on them, and `scripts\shift_test.py` moves copies and runs R8. Neither downloads the French and Italian tiles they were used on. [season.md](docs/season.md#repeat-it) lists them, with the full commands.

## Licence

The code and text are under the [Apache 2.0](LICENSE) licence. Copyright 2026 Ziv Shapira.

That does not cover the satellite data. The tiles behind the pictures in [real-tiles.md](docs/real-tiles.md) and [season.md](docs/season.md) are NASA's HLS v2.0, made from Landsat data (USGS and NASA) and Sentinel-2 data (European Union and ESA). The pictures contain modified Copernicus Sentinel data 2022, 2023, 2025 and 2026. NASA, USGS and ESA do not endorse this project.
