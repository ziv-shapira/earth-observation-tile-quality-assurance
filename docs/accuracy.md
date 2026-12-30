# Accuracy on simulated tiles

The check caught 359 of 425 (84%, 95% interval 81–88%) of the defects its rules target,
and 2 of 75 (3%, 95% interval 1–9%) of the defects no rule targets yet.
It flagged 34 of 200 (17%, 95% interval 12–23%) of the good tiles by mistake:
0 blocked, the rest sent for review.

**This is not real-world accuracy.** The tiles are simulated, and the mix and severity of defects
were chosen for this test. It shows which kinds of defect the rules can and cannot see.

A cloud filter that rejects tiles with more than 20% cloud caught
25 of 425 (6%, 95% interval 4–9%) of the targeted defects and
0 of 75 (0%, 95% interval 0–5%) of the others.
It flagged 1 of 200 (0.5%, 95% interval 0–3%) of the good tiles.

## Defects the rules target

| Defect | What was planted | `FAIL` | `WARN` | Missed | Cloud filter caught |
| --- | --- | --- | --- | --- | --- |
| Heavy cloud | 30–90% of the tile is cloud, correctly marked in the cloud mask | 13 | 12 | 0 | 25 |
| Gap | 3–50% of pixels missing, marked as missing | 8 | 16 | 1 | 0 |
| Impossible values | 0.01–5% of pixels negative or above 100% reflectance | 7 | 7 | 11 | 0 |
| Saturation | 0.1–10% of pixels saturated | 3 | 10 | 12 | 0 |
| Missing band | one required file absent | 25 | 0 | 0 | 0 |
| Cut-off file | one file truncated to 10–90% of its length | 25 | 0 | 0 | 0 |
| Wrong map zone | neighbouring UTM zone in every file | 25 | 0 | 0 | 0 |
| Band on another grid | one band's coordinates moved by one pixel | 25 | 0 | 0 | 0 |
| Conflicting copy | same tile ID as another tile, different pixels | 25 | 0 | 0 | 0 |
| Repeated tile | exact copy of another tile under a new date | 0 | 25 | 0 | 0 |
| Zero-filled gap | 3–50% of pixels lost but stored as 0, not as missing | 22 | 3 | 0 | 0 |
| Stripes | every 8th row 10–50% too dark in one band | 0 | 25 | 0 | 0 |
| Irregular stripes | rows or columns 2–20% too dark or bright, 1–3 lines wide, every 5–40 lines | 0 | 15 | 10 | 0 |
| Wide stripes | rows or columns 5–20% too dark or bright, 4–8 lines wide, every 20–60 lines | 0 | 7 | 18 | 0 |
| Zeros in one band | 3–50% of pixels lost and stored as 0 in one band only | 23 | 2 | 0 | 0 |
| Small gap in one band | a square of 0.01–1% of pixels stored as 0 in one band only | 0 | 13 | 12 | 0 |
| Swapped bands | the files of any two bands exchanged | 0 | 23 | 2 | 0 |

## Defects no rule targets yet

| Defect | What was planted | `FAIL` | `WARN` | Missed | Cloud filter caught |
| --- | --- | --- | --- | --- | --- |
| Unmarked cloud | 10–50% cloud that the cloud mask does not show | 0 | 0 | 25 | 0 |
| Shifted band | one band's image moved 1–5 pixels, coordinates unchanged | 0 | 0 | 25 | 0 |
| Wrong brightness | one band 10–30% too bright or too dark | 0 | 2 | 23 | 0 |

## Method

- 25 tiles per defect and 200 good tiles, each 240 × 240 pixels, all S30.
- "Caught" means `WARN` or `FAIL`. "Missed" means `PASS`.
- Severity is drawn at random from the range shown. Impossible values and saturation favour small
  amounts. Ranges start below the `WARN` limits on purpose, so mild defects can be missed.
- Good tiles have 0–20% cloud and 0–3% missing pixels. Cloud shadow comes on top of the cloud.
- Tiles with other defects have at most 10% cloud and 2% missing pixels, so that natural cloud
  does not get the credit.
- The rules, limits and defect definitions were fixed before this run, on tiles with new seeds.
- This is the fifth run. The first missed zero-filled gaps and stripes, so R11 and R10 were added.
  The second showed that R10 missed stripes wider than one line, so it was extended to five.
  The third missed every tile with zeros in one band, so R12 was added.
  The fourth missed 24 of 25 tiles with red and green swapped, so R13 was added.
  Those rows show progress on known weaknesses, not a blind test.
- Swapped bands can now be any two, not only red and green. Simulated land follows the same order
  of brightness that R13 looks for, so that row is an easy test. Real land varies more.
- Small gaps in one band are a harder variant. R12 ignores zeros that
  do not form a solid patch of 3 × 3 pixels, because single zeros are normal over dark water.
- Wide stripes are a harder variant too. Those 6 to 8 lines wide are beyond
  what R10 looks for.
- Simulated land has no water, snow, haze or steep terrain, where false alarms are most likely.

Repeat it with `python scripts/evaluate.py`. The seeds are fixed. Every case is in
[accuracy.json](accuracy.json).
