# eoqa

A quality gate for Earth observation tiles. It gives every tile in a batch one verdict, `PASS`, `WARN` or `FAIL`, with the reason, a pixel mask and a provenance record.

It supports NASA HLS v2.0 surface reflectance (S30 and L30, 30 m), one GeoTIFF per layer. Rules R1 to R7 work today.

## Try it

Needs Python 3.11 or later. In PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\eoqa sample data\sample
.venv\Scripts\eoqa check data\sample --policy policies\default.toml --out out\sample
```

The sample is synthetic. Four of its six tiles are bad on purpose, so the last command exits with code 1.

For two full-size simulated tiles, one S30 and one L30, run `eoqa simulate data\simulated` and check that folder the same way. Expect `PASS` for S30 and `WARN` for L30, which has an empty corner.

To test real tiles, run `scripts\fetch_tiles.py`. It needs a free NASA Earthdata token.

## Output

| Path | Content |
| --- | --- |
| `records/<granule>.json` | Verdict, score, every check with its measured value and limits, input hashes, versions |
| `masks/<granule>_reasons.tif` | One bit per reason; the record's `mask_bits` names them |
| `summary.geojson` | Footprint and verdict of every tile |

If the same granule ID appears twice in a batch, the second record is named `<granule>__2`.

Exit codes: `0` no tile failed, `1` at least one failed, `2` the run could not start. `WARN` does not block.

## Rules

| Rule | Checks | Percentage of |
| --- | --- | --- |
| R1 | Layers present, readable, right type and product version | |
| R2 | UTM zone matches the tile ID, 30 m grid, all layers aligned | |
| R3 | Missing pixels | All pixels |
| R4 | Impossible reflectance | Clear pixels |
| R5 | Saturated pixels | Non-missing pixels |
| R6 | Cloud and cloud shadow | Non-missing pixels |
| R7 | Duplicates within the batch | |

The most severe result wins. A tile that fails R1 or R2 is not checked further, has no mask and scores 0. The score is the share of usable pixels and never sets the verdict.

Every limit lives in [`policies/default.toml`](policies/default.toml).

## Known limits

- **The limits are not calibrated.** They are starting proposals until they are tested on labelled tiles.
- **Not yet run on real HLS files.** All tests use synthetic tiles. The Fmask bits follow [NASA's HLS v2.0 tutorial](https://github.com/nasa/HLS-Data-Resources/blob/main/python/tutorials/HLS_Tutorial.ipynb).
- R6 does not count pixels next to cloud or shadow (Fmask bit 2). Add 2 to `cloud_bits` for a stricter check.
- Percentages cover the whole tile. There is no area of interest yet.
- Baseline, season and noise checks (R8 to R10), the review screen and the API are not built.

## Develop

```powershell
.venv\Scripts\python -m pytest -n 4
.venv\Scripts\ruff check .
```
