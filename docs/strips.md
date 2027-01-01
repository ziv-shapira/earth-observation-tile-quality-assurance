# Single faulty strips in real tiles

What happens if one strip of a tile goes wrong? This test planted 112 strips, one at a time, in copies of two real tiles: a dry area (`HLS.S30.T36RXV.2026296T082011.v2.0`) and French farmland (`HLS.S30.T31UDP.2026189T104621.v2.0`).

The first run, with rules `0.10.0`, missed every strip that was only too dark or too bright. Rule R14 was then added (policy `default-10`, rules `0.11.0`), and the same strips were planted again.

Each strip ran from the top of the tile to the bottom. It was 2, 5, 20 or 100 pixels wide (60 m to 3 km), and either straight or tilted by 10 degrees, roughly like a satellite's path. The undamaged copies had no flags.

| Fault | Strips | Flagged before R14 | Flagged with R14, dry area | Flagged with R14, farmland |
| --- | --- | --- | --- | --- |
| Every band 30% darker | 16 | 0 | 8 of 8 | 8 of 8 |
| Red band 30% darker | 16 | 0 | 8 of 8 | 8 of 8 |
| Red band 30% brighter | 16 | 0 | 8 of 8 | 2 of 8 |
| Red band 10% darker | 16 | 0 | 6 of 8 | 0 of 8 |
| Zeros, in every band or in red only | 32 | 24 | 12 of 16 | 12 of 16 |
| Marked as missing | 16 | 0 | 0 of 8 | 0 of 8 |

- **R14 caught 48 of the 64 strips that were too dark or too bright.** R14 was designed on these two tiles, among others, so this is an optimistic figure.
- **Zeros are caught by R11 and R12,** from a width of 5 pixels. The 8 they missed were 2 pixels wide.
- **Strips marked as missing are not hidden.** The widest covers 2.7% of the tile, below the 5% limit of R3. The pixels are still marked in the mask.

## How R14 works

A faulty strip has two straight, parallel edges that cross the whole tile. R14 searches every band for such a pair, from top to bottom and from left to right, tilted by up to 15 degrees. Brightness must jump the same way all along the first edge and jump back all along the second. The score is 100% if every pixel agrees, and the limit is 60%.

## Tiles it was not designed on

After the rule was fixed, it ran on seven tiles of Italian farmland (`T32TPQ`), red and near infrared only, using the same lines of pixels that the tool reads.

- **No false alarms.** The highest score was 36%. Among the 21 tiles used to design the rule, it was 53%, on a faint line tilted by 12 degrees in the dry area. That is probably a real seam between two of Sentinel-2's detectors.
- **Near infrared works well, red does not.** With strips 10 to 30% too dark or 30% too bright planted in two of these tiles, it caught 12 of 14 in near infrared and 2 of 18 in red. Red changes so much from field to field that it hides the strip.

## Limits of this test

- The strips are simulated, with sharp edges and an even change in brightness. Real faults may look different.
- Each width and direction was tried in one place per tile.
- R8 and R9 were not part of it.
- R14 misses strips wider than 256 pixels, strips at the very edge of a tile and strips that cross less than about 60% of it. Cloudy tiles often cannot be judged.

## Repeat it

The tiles need all six bands and `Fmask`. `fetch_tiles.py` downloads the first one, but not the French one. Each run takes about 20 minutes. The Italian test has no script of its own.

```powershell
.venv\Scripts\python scripts\strip_test.py data\real 2026296 out\strips
.venv\Scripts\python scripts\strip_test.py data\france 2026189 out\strips
```

Data: NASA HLS v2.0, [HLSS30](https://doi.org/10.5067/HLS/HLSS30.002).
