# eoqa: a quality gate for satellite tiles

[![tests](https://github.com/ziv-shapira/spaceweather/actions/workflows/tests.yml/badge.svg)](https://github.com/ziv-shapira/spaceweather/actions/workflows/tests.yml)

Clouds, gaps and misplaced tiles quietly spoil maps and machine learning models. `eoqa` checks a folder of satellite tiles before they are used. Each tile gets `PASS`, `WARN` or `FAIL`, with the reason, a pixel mask and a record of how the verdict was reached.

![Report for a sample batch: each tile's image, the flagged areas, the verdict and the reason](docs/report.png)

*The report for the built-in sample batch. The tiles are simulated.*

It reads NASA [HLS v2.0](https://hls.gsfc.nasa.gov/products-description/) tiles, from Sentinel-2 (S30) and Landsat (L30), with one GeoTIFF per layer.

## Try it

You need Python 3.11 or later. No data or account is needed. In PowerShell:

```powershell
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
| R3 | Missing pixels | 5% | 30% | All pixels |
| R4 | Impossible reflectance | 0.1% | 1% | Clear pixels |
| R5 | Saturated pixels | 0.5% | 5% | Non-missing pixels |
| R6 | Cloud and cloud shadow | 20% | 60% | Non-missing pixels |
| R7 | Duplicates within the batch | | | |

The most severe result sets the verdict. The limits live in [`policies/default.toml`](policies/default.toml).

## What you get

| Path | Content |
| --- | --- |
| `report.html` | One page with every tile's image, mask, verdict and reasons. It needs no other files. |
| `records/<granule>.json` | Verdict, measured values and limits, input hashes, policy and rules versions |
| `masks/<granule>_reasons.tif` | One bit per reason, on the tile's own grid; the record's `mask_bits` names them |
| `summary.geojson` | Footprint and verdict of every tile |

If the same granule ID appears twice in a batch, the second record is named `<granule>__2`.

Exit codes let a pipeline stop on a bad batch: `0` no tile failed, `1` at least one failed, `2` the run could not start. `WARN` does not block.

## Accuracy

Measured on 600 simulated tiles with known defects, with definitions fixed before the first run:

| Tiles | Flagged by `eoqa` | Flagged by a 20% cloud filter |
| --- | --- | --- |
| 250 with defects the rules target | 230 (92%) | 25 (10%) |
| 150 with defects no rule targets yet | 0 | 0 |
| 200 good tiles | 34 (17%), all `WARN` | 1 (0.5%) |

- **Misses among targeted defects:** all 20 were mild cases of impossible values or saturation, below the `WARN` limits.
- **Blind spots:** cloud missing from the cloud mask, gaps stored as zeros, shifted bands, stripes, wrong brightness and swapped bands.
- **False alarms:** all 34 were cloudy but usable tiles, where cloud plus shadow passed 20%. None was blocked.

This is not real-world accuracy: the tiles and the mix of defects are artificial. See the [full results and method](docs/accuracy.md).

## Design decisions

- **Fixed rules, not a model.** Every verdict can be traced to a measured value and a limit, and a rerun gives the same answer.
- **Cheap checks first.** A tile that fails R1 or R2 is blocked before its pixels are read. It has no mask and scores 0.
- **The score never sets the verdict.** It is the share of usable pixels, for ranking tiles. A tile can score well and still fail.
- **A check that could not run is not a pass.** If the policy requires it, the tile gets at least `WARN`.
- **UTM is recognised by its parameters.** A file can describe UTM without a standard code, and a lookup can then return an unrelated one.
- **The policy file is hashed into every record,** so a verdict can be tied to the exact limits behind it.

## Limits

- **Not yet run on real HLS files.** All results so far are on simulated tiles.
- **The thresholds are starting proposals.** They are not calibrated on labelled tiles, so there is no real-world accuracy figure yet.
- R6 trusts the cloud mask that comes with HLS, so it inherits that mask's mistakes. Its bits follow [NASA's HLS tutorial](https://github.com/nasa/HLS-Data-Resources/blob/main/python/tutorials/HLS_Tutorial.ipynb).
- R6 does not count pixels next to cloud or shadow. Add bit 2 to `cloud_bits` for a stricter check.
- Percentages cover the whole tile, not an area of interest.

## Related tools

- [oxigeo-qc](https://docs.rs/crate/oxigeo-qc): general raster checks in Rust.
- [OmniCloudMask](https://omnicloudmask.readthedocs.io/en/latest/index.html): cloud and shadow detection with deep learning.
- [rio-cogeo](https://pypi.org/project/rio-cogeo/): validates Cloud Optimized GeoTIFF files.

## Develop

```powershell
.venv\Scripts\python -m pytest -n 4
.venv\Scripts\ruff check .
```

- `eoqa simulate data\simulated` writes two full-size simulated tiles. Expect `PASS` for S30, and `WARN` for L30, which has an empty corner.
- `python scripts\evaluate.py` repeats the accuracy test. It takes several minutes.
- `python scripts\fetch_tiles.py` downloads two real tiles. It needs a free NASA Earthdata token.

## Licence

[Apache 2.0](LICENSE). Copyright 2026 Ziv Shapira.
