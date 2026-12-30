# First run on real tiles

Four real NASA HLS v2.0 tiles of one area on the eastern Mediterranean coast, checked on 29 December 2026 with the default policy (`default-4`, rules `0.4.0`).

![Report for the four real tiles: each tile's image, the flagged areas, the verdict and the reasons](real-tiles.png)

| Tile | Verdict | Why | Usable pixels |
| --- | --- | --- | --- |
| Sentinel-2, 10 December 2026<br>`HLS.S30.T36RXV.2026344T082331.v2.0` | `FAIL` | 78.4% cloud and shadow, 0.98% impossible values | 21.3% |
| Landsat, 7 December 2026<br>`HLS.L30.T36RXV.2026341T081118.v2.0` | `WARN` | 52.7% cloud and shadow, 15.3% missing | 40.1% |
| Landsat, 20 November 2026<br>`HLS.L30.T36RXV.2026324T081727.v2.0` | `WARN` | 44.7% missing | 55.3% |
| Sentinel-2, 23 October 2026<br>`HLS.S30.T36RXV.2026296T082011.v2.0` | `PASS` | No problems found | 100.0% |

## What it shows

- **The files work as they come.** Names, projection, grid and layers of all four passed R1 and R2.
- **No false stripe or zero-gap alarms.** Fields, roads and the coastline did not set off R10 or R11.
- **R12 was added later** (rules `0.8.0`) and changed none of these verdicts. Up to 1.5% of a tile reads 0 in some band, almost all over water, but solid patches cover at most 0.003%. In 24 more real tiles, checked in the red and near-infrared bands only, they cover at most 0.004%.
- **R13 was added later** (rules `0.10.0`) to find swapped bands, and was designed on these four tiles. As downloaded, 2 to 8% of their clear land had its bands in an unlikely order, far below the 50% limit. With every possible pair of bands swapped in turn, it caught 51 of 60 swaps. The nine it missed all involved the second shortwave band, which looks like red, green or near infrared on dry land.
- **R13 was then tested unchanged on French farmland,** the tile `HLS.S30.T31UDP.2026189T104621.v2.0` from July 2026. As downloaded it passed, with 7.5% of its clear land in an unlikely order. The rule caught 14 of 15 swaps and missed green with the second shortwave band. At first it named a single pair, and in two of the 14 it was the wrong one, because green and the second shortwave band look alike over crops. The reason now lists every pair that would explain the problem. Across all five tiles, the right pair was on the list in all 65 catches, and the list never had more than two pairs. To repeat this, run `scripts/swap_test.py` on a tile that has all its bands.
- **Cloud and coverage match the metadata.** The files list 78, 53, 0 and 0% cloud, in the order above. This is a check on the arithmetic, not on the cloud mask, because R6 reads the mask that comes with the tile.
- **One limit was too strict, and has changed.** The November Landsat tile is clear, but the satellite's path covered only 55% of it. That is normal for Landsat, yet the first run blocked the tile, because more than 30% was missing. Landsat tiles are now blocked only above 90%, and partly covered ones go to a person. The table shows the result after the change.
- **Impossible values appear around real clouds.** The cloudy Sentinel-2 tile has reflectance below −0.01 in 0.98% of its clear pixels.

Four tiles are far too few for an accuracy figure, and nobody has labelled them independently.

## Repeat it

```powershell
.venv\Scripts\python scripts\fetch_tiles.py
.venv\Scripts\eoqa check data\real --out out\real
```

The download is about 560 MB and needs no account. The output folder must be new or empty.

The pictures contain modified Copernicus Sentinel data 2026.

Data: NASA HLS v2.0, [HLSS30](https://doi.org/10.5067/HLS/HLSS30.002) and [HLSL30](https://doi.org/10.5067/HLS/HLSL30.002), from the copy on [Microsoft's Planetary Computer](https://planetarycomputer.microsoft.com/).
