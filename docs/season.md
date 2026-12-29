# The seasonal check on real earlier years

Rule R9 compares a tile with the same time of year in earlier years. These are its results on real Sentinel-2 tiles from two areas, each against the years before it. Policy `default-6`, rules `0.6.0`.

| Area | Tile | Earlier tiles used | Unusual share of vegetated land | Result |
| --- | --- | --- | --- | --- |
| Dry, eastern Mediterranean (`T36RXV`) | 26 October 2024 | 6 | 15.3% | `WARN` |
| | 16 October 2025 | 6 | 7.8% | `PASS` |
| | 23 October 2026 | 10 | 4.3% | `PASS` |
| Farmland south of Paris (`T31UDP`) | 3 July 2025 | 5 | 7.9% | `PASS` |
| | 8 July 2026 | 6 | 5.9% | `PASS` |

R9 sends a tile to a person above 10%.

## Why it measures vegetated land

R9 first counted all clear land. In the dry area, that gave at most 1.2%, because desert hardly changes, so the check could never have reached 10%. It now counts only land with a greenness (NDVI) of at least 0.3 in this tile or an earlier one.

The rule was changed after seeing the dry area, so those three results are not an independent test. The French tiles are: the rule was fixed before they were downloaded.

## What was flagged

![Three close-ups of the dry area. Each row shows the 2026 tile, greenness in 2025, greenness in 2026, and the flagged land](season.png)

*Dry area, 23 October 2026. From left: the tile in natural colour, greenness on 16 October 2025, greenness on 23 October 2026, and the flagged land. This picture was made with the first version of the rule.*

![Three close-ups of French farmland. Each row shows greenness in 2022, 2025 and 2026, and the flagged land](season-france.png)

*South of Paris, 8 July 2026. From left: greenness on 19 July 2022, 3 July 2025 and 8 July 2026, and the flagged land. The rows are the most flagged place, a place more flagged than nine in ten, and a typical one.*

In both pictures, green is greener than in the earlier years, brown is less green, and each close-up is 5.4 km wide.

- **Most flags are whole fields.** Farmers grow something else each year, and a few earlier years do not cover every crop.
- **Ordinary farmland comes close to the limit.** With 5 or 6 earlier tiles, 6 to 8% is flagged with nothing wrong. More earlier tiles should lower that. Fewer could push a good tile over 10%.
- **Some flags are thin lines along field edges.** Those are probably small shifts between images, not change on the ground.
- **The 2024 tile stands out.** Its vegetation loss was concentrated in a few places. The cause was not looked into.

Five tiles from two areas are too few to call 10% the right limit.

## Repeat it

For the dry area:

```powershell
.venv\Scripts\python scripts\fetch_tiles.py
.venv\Scripts\python scripts\fetch_tiles.py --earlier
.venv\Scripts\eoqa check data\real --policy policies\default.toml --out out\season --baseline data\earlier
```

The downloads are about 1.1 GB together and need no account. The 2024, 2025 and French results came from running R9 alone, on red, near-infrared and `Fmask` files only.

French tiles: `2022200T105041`, `2023175T104621`, `2023190T104629`, `2024180T105031`, `2024200T105031`, `2025184T105051` and `2026189T104621`, all `HLS.S30.T31UDP`.

The pictures contain modified Copernicus Sentinel data 2022, 2025 and 2026. Data: NASA HLS v2.0, [HLSS30](https://doi.org/10.5067/HLS/HLSS30.002), from the copy on [Microsoft's Planetary Computer](https://planetarycomputer.microsoft.com/).
