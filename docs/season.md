# The seasonal check on real earlier years

Rule R9 compares a tile with the same time of year in earlier years. This is its first run on real data: the Sentinel-2 tile from 23 October 2026 against ten tiles from October and early November 2021 to 2025. Policy `default-5`, rules `0.5.0`.

**Result: `PASS`.** 0.42% of the clear land was unusual for the season, far below the 10% limit.

![Three close-ups. Each row shows the 2026 tile, greenness in 2025, greenness in 2026, and the flagged land](season.png)

*The three close-ups around the most flagged places, each 5.4 km wide. From left: the tile in natural colour, greenness on 16 October 2025, greenness on 23 October 2026, and what R9 flagged. Green is greener than in any earlier year, brown is less green.*

## What it shows

- **The flags are real changes.** In the close-ups they follow the edges of whole fields that are green in 2026 and were not in 2025. There is little scattered noise.
- **They are crops, not bad data.** This is what R9 is meant to leave to a person.
- **The 10% limit hides them here.** Most of this area is desert, which hardly changes. Only 4.4% of the land had a greenness (NDVI) above 0.3 in 2025 or 2026. Of that land, 7.2% was flagged.

The same check on earlier tiles, each against the years before it:

| Tile | Earlier tiles used | Unusual land |
| --- | --- | --- |
| 26 October 2024 | 6 | 1.16% |
| 16 October 2025 | 6 | 0.62% |
| 23 October 2026 | 10 | 0.42% |

In 2024 most of the flagged land was less green than before, and it was concentrated in a few places. The cause was not looked into.

So the check finds real change without flooding the tile with false alarms, but three tiles of one dry area cannot show whether 10% is the right limit. In dry areas a limit on vegetated land alone would probably work better.

The other three tiles in [real-tiles.md](real-tiles.md) were recorded as `NOT_RUN`, because their dates are too far from this season.

## Repeat it

```powershell
.venv\Scripts\python scripts\fetch_tiles.py
.venv\Scripts\python scripts\fetch_tiles.py --earlier
.venv\Scripts\eoqa check data\real --policy policies\default.toml --out out\season --baseline data\earlier
```

The downloads are about 1.1 GB together and need no account.

The pictures contain modified Copernicus Sentinel data 2025 and 2026. Data: NASA HLS v2.0, [HLSS30](https://doi.org/10.5067/HLS/HLSS30.002), from the copy on [Microsoft's Planetary Computer](https://planetarycomputer.microsoft.com/).
