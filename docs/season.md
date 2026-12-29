# The seasonal check on real earlier years

Rule R9 compares a tile with the same time of year in earlier years. These are its results on six real Sentinel-2 tiles from three areas, each against the years before it. Policy `default-6`, rules `0.7.0`.

| Area | Tile | Earlier tiles used | Unusual share of vegetated land | Result |
| --- | --- | --- | --- | --- |
| Dry, eastern Mediterranean (`T36RXV`) | 26 October 2024 | 6 | 8.3% | `PASS` |
| | 16 October 2025 | 6 | 4.1% | `PASS` |
| | 23 October 2026 | 10 | 2.6% | `PASS` |
| Farmland south of Paris (`T31UDP`) | 3 July 2025 | 5 | 4.9% | `PASS` |
| | 8 July 2026 | 6 | 3.6% | `PASS` |
| Po Valley, northern Italy (`T32TPQ`) | 28 June 2026 | 6 | 3.1% | `PASS` |

R9 sends a tile to a person above 10%.

**Only the Italian tile is an independent test of the current rule.** The rule was fixed before that tile was downloaded. It was changed after seeing the other two areas.

## How the rule changed

| Tile | Vegetated land only | Thin flags dropped too |
| --- | --- | --- |
| Dry area, 2024 | 15.3%, `WARN` | 8.3%, `PASS` |
| Dry area, 2025 | 7.8% | 4.1% |
| Dry area, 2026 | 4.3% | 2.6% |
| South of Paris, 2025 | 7.9% | 4.9% |
| South of Paris, 2026 | 5.9% | 3.6% |

- **Vegetated land only.** R9 first counted all clear land. In the dry area that gave at most 1.2%, because desert hardly changes. It now counts only land with a greenness (NDVI) of at least 0.3 in this tile or an earlier one.
- **No thin flags.** Many flags were lines one or two pixels wide along field edges, probably from small shifts between images. A flag now has to be part of a patch of at least 3 x 3 pixels (90 m). Real changes smaller than that are ignored too.

## What was flagged

In all three pictures, green is greener than in the earlier years, brown is less green, black is cloud, shadow or water, and each close-up is 5.4 km wide. The rows are the most flagged place, a place more flagged than nine in ten, and a typical one.

![Three close-ups of Italian farmland. Each row shows greenness in 2023, 2025 and 2026, and the flagged land](season-italy.png)

*Po Valley, 28 June 2026. From left: greenness on 22 June 2023, 26 June 2025 and 28 June 2026, and the flagged land.*

![Three close-ups of French farmland. Each row shows greenness in 2022, 2025 and 2026, and the flagged land](season-france.png)

*South of Paris, 8 July 2026. From left: greenness on 19 July 2022, 3 July 2025 and 8 July 2026, and the flagged land.*

![Three close-ups of the dry area. Each row shows the 2026 tile, greenness in 2025, greenness in 2026, and the flagged land](season.png)

*Dry area, 23 October 2026. From left: the tile in natural colour, greenness on 16 October 2025, greenness on 23 October 2026, and the flagged land.*

- **Most flags are whole fields or large parts of them.** Farmers grow something else each year, and a few earlier years do not cover every crop.
- **Five of the six tiles have 3 to 5% flagged.** Nothing is known to be wrong with them.
- **The 2024 tile stands out, but passes.** Its vegetation loss was concentrated in a few places. The cause was not looked into. A lower limit would send it to a person, but six tiles are too few to choose one.

R9 has not been tested on a tile known to be bad, so these results say little about what it would catch.

## Repeat it

For the dry area in 2026:

```powershell
.venv\Scripts\python scripts\fetch_tiles.py
.venv\Scripts\python scripts\fetch_tiles.py --earlier
.venv\Scripts\eoqa check data\real --policy policies\default.toml --out out\season --baseline data\earlier
```

The downloads are about 1.1 GB together and need no account. The results above came from running R9 alone, and the script does not download the French and Italian tiles. For those, only the red, near-infrared and `Fmask` files were used:

- **France,** `HLS.S30.T31UDP`: `2022200T105041`, `2023175T104621`, `2023190T104629`, `2024180T105031`, `2024200T105031`, `2025184T105051`, `2026189T104621`
- **Italy,** `HLS.S30.T32TPQ`: `2022196T101559`, `2023173T100601`, `2023198T100559`, `2024193T100559`, `2024198T100601`, `2025177T100559`, `2026179T101041`

The pictures contain modified Copernicus Sentinel data 2022, 2023, 2025 and 2026. Data: NASA HLS v2.0, [HLSS30](https://doi.org/10.5067/HLS/HLSS30.002), from the copy on [Microsoft's Planetary Computer](https://planetarycomputer.microsoft.com/).
