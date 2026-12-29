# The shift check on real tiles

Rule R8 measures how far a tile's image has moved against earlier tiles of the same place. It lines up edges that stay put, such as roads and field borders. Policy `default-8`, rules `0.9.0`.

R8 gives `WARN` above 0.5 pixels (15 m) and `FAIL` above 1 pixel (30 m).

## Good tiles

The rule was designed on a dry area in the eastern Mediterranean (`T36RXV`), then fixed before it was run on farmland in France (`T31UDP`) and Italy (`T32TPQ`).

| Area | Tiles judged | Largest shift measured | Flagged |
| --- | --- | --- | --- |
| Dry area | 9 | 0.09 pixels | 0 |
| France | 3 | 0.04 pixels | 0 |
| Italy | 4 | 0.05 pixels | 0 |

Another 12 tiles could not be judged: 9 had fewer than three earlier tiles, and 3 had too little clear land in common with them.

## Tiles moved on purpose

Copies of the 2026 French and Italian tiles were moved by known distances in random directions. In 32 copies the red and near-infrared images moved together. In 8 only the near-infrared one did, by 0.9 or 2 pixels. Two copies were not moved.

| Moved by | Copies | `PASS` | `WARN` | `FAIL` |
| --- | --- | --- | --- | --- |
| Nothing | 2 | 2 | 0 | 0 |
| 0.25 or 0.4 pixels | 8 | 8 | 0 | 0 |
| 0.6 or 0.9 pixels | 12 | 1 | 9 | 2 |
| 1.1 to 20 pixels | 20 | 0 | 0 | 20 |

- **The measurement was within 0.2 pixels every time.** Close to a limit, that can tip a verdict: one copy moved by 0.6 pixels passed, and two moved by 0.9 were blocked.
- **It found a shift in one band only,** and named the band.

## Limits

- **Only the red and near-infrared bands are checked.** A shift in another band alone goes unseen.
- **It needs clear land.** Fewer than five clear windows in common with an earlier tile, each 7.7 km wide, is too few. So cloudy tiles are often not judged.
- **It trusts the earlier tiles.** It takes the middle value of up to five, so one bad one does not decide, but most of them must be right.
- **A shift of more than 64 pixels cannot be measured.** The tile should then get `WARN` for not lining up.
- **The moved copies are simulated.** No real tile with a known shift has been tested.

## Repeat it

With the French and Italian tiles listed in [season.md](season.md#repeat-it):

```powershell
.venv\Scripts\python scripts\shift_test.py data\france 2026189 out\shift
.venv\Scripts\python scripts\shift_test.py data\italy 2026179 out\shift
```

Data: NASA HLS v2.0, [HLSS30](https://doi.org/10.5067/HLS/HLSS30.002) and [HLSL30](https://doi.org/10.5067/HLS/HLSL30.002).
