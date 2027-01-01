# Single faulty strips in real tiles

What happens if one strip of a tile goes wrong? This test planted 112 strips, one at a time, in copies of two real tiles: a dry area (`HLS.S30.T36RXV.2026296T082011.v2.0`) and French farmland (`HLS.S30.T31UDP.2026189T104621.v2.0`). Policy `default-9`, rules `0.10.0`, not changed for the test.

**Strips of zeros are caught from a width of 5 pixels. Strips that are only too dark or too bright all pass.**

Each strip ran from the top of the tile to the bottom. It was 2, 5, 20 or 100 pixels wide (60 m to 3 km), and either straight or tilted by 10 degrees, roughly like a satellite's path. The undamaged copies had no flags.

| Fault | Strips | Flagged | Not flagged |
| --- | --- | --- | --- |
| Zeros, in every band or in red only | 32 | 24, all `WARN` | The 8 that were 2 pixels wide |
| Red band 10% darker, 30% darker or 30% brighter | 48 | 0 | All |
| Every band 30% darker | 16 | 0 | All |
| Marked as missing | 16 | 0 | All, as intended |

- **Missing pixels are not hidden.** The widest strip covers 2.7% of the tile, below the 5% limit of R3. The pixels are still marked in the mask.
- **Straight, narrow strips were noticed but not flagged.** R10 found all 16 that were 2 or 5 pixels wide, but they cover at most 0.14% of the columns. Its limit is 2%, because it looks for repeated stripes.
- **Wide or tilted strips were not noticed at all.** R10 looks for bands of up to 5 lines along rows and columns. A tilted strip crosses many columns and stays in none of them.

## Limits of this test

- The strips are simulated, with sharp edges and an even change in brightness. Real faults may look different.
- Each width and direction was tried in one place per tile.
- R8 and R9 were not part of it.

## Repeat it

The tiles need all six bands and `Fmask`. `fetch_tiles.py` downloads the first one, but not the French one.

```powershell
.venv\Scripts\python scripts\strip_test.py data\real 2026296 out\strips
.venv\Scripts\python scripts\strip_test.py data\france 2026189 out\strips
```

Data: NASA HLS v2.0, [HLSS30](https://doi.org/10.5067/HLS/HLSS30.002).
