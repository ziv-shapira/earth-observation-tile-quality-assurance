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

## Planted damage

The tiles above have no known faults, so they cannot show what R9 catches. For that, damage of known size was planted in copies of the 2026 French and Italian tiles. The kinds, sizes and rule were fixed before the first result.

The table counts how often R9 gave `WARN`. Each size was tried eight times: on each tile, one round patch in three random places, and once as scattered 300 m squares. Sizes are shares of the clear land.

| Damage | 5% | 10% | 20% | 30% | 50% | Noticed when everywhere |
| --- | --- | --- | --- | --- | --- | --- |
| Stripped bare (greenness 0.1) | 0 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 90–94% |
| Half the greenness lost | 0 of 8 | 5 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 68–71% |
| A quarter of the greenness lost | 0 of 8 | 1 of 8 | 3 of 8 | 6 of 8 | 8 of 8 | 32–38% |
| Unusually green (greenness 0.9) | 0 of 8 | 2 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 51–56% |

The last column is the share of the damaged land that R9 flagged when all clear land was damaged. All of those cases gave `WARN`.

- **Severe damage warns from 10 to 20% of the land.** Damage to 5% never did, whatever its kind.
- **Mild loss is mostly missed.** When a quarter of the greenness is lost, only about a third of the damaged land is flagged. The rest stays inside its usual range, because crops change from year to year.
- **Small scattered damage is not seen.** Specks of 2 x 2 pixels stripped bare over 25% of the land still passed. They also break up real patches, so the flagged share went down, from 5.1% to 2.9% in France.
- **Ordinary change helps reach the limit.** Undamaged, the two copies were already at 5.1% and 3.1%. A tile with less natural change needs more damage before it warns.

This is simulated damage in real tiles: only greenness changes, with sharp edges. Land at 0.1 is barer than many harvested fields, so the first row is an easy case. To save memory, the test used the central quarter of each tile (55 km wide), so its undamaged figures differ from those above.

## Repeat it

For the planted damage, with the tiles listed below in `data\france` and `data\italy`:

```powershell
.venv\Scripts\python scripts\season_damage.py data\france 2026189 out\damage
.venv\Scripts\python scripts\season_damage.py data\italy 2026179 out\damage
```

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
