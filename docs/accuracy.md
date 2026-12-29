# Accuracy on simulated tiles

The check caught 230 of 250 (92%, 95% interval 88–95%) of the defects its rules target,
and 0 of 150 (0%, 95% interval 0–2%) of the defects no rule targets yet.
It flagged 34 of 200 (17%, 95% interval 12–23%) of the good tiles by mistake:
0 blocked, the rest sent for review.

**This is not real-world accuracy.** The tiles are simulated, and the mix and severity of defects
were chosen for this test. It shows which kinds of defect the rules can and cannot see.

A cloud filter that rejects tiles with more than 20% cloud caught
25 of 250 (10%, 95% interval 7–14%) of the targeted defects and
0 of 150 (0%, 95% interval 0–2%) of the others.
It flagged 1 of 200 (0.5%, 95% interval 0–3%) of the good tiles.

## Defects the rules target

| Defect | What was planted | `FAIL` | `WARN` | Missed | Cloud filter caught |
| --- | --- | --- | --- | --- | --- |
| Heavy cloud | 30–90% of the tile is cloud, correctly marked in the cloud mask | 16 | 9 | 0 | 25 |
| Gap | 3–50% of pixels missing, marked as missing | 11 | 14 | 0 | 0 |
| Impossible values | 0.01–5% of pixels negative or above 100% reflectance | 7 | 9 | 9 | 0 |
| Saturation | 0.1–10% of pixels saturated | 2 | 12 | 11 | 0 |
| Missing band | one required file absent | 25 | 0 | 0 | 0 |
| Cut-off file | one file truncated to 10–90% of its length | 25 | 0 | 0 | 0 |
| Wrong map zone | neighbouring UTM zone in every file | 25 | 0 | 0 | 0 |
| Band on another grid | one band's coordinates moved by one pixel | 25 | 0 | 0 | 0 |
| Conflicting copy | same tile ID as another tile, different pixels | 25 | 0 | 0 | 0 |
| Repeated tile | exact copy of another tile under a new date | 0 | 25 | 0 | 0 |

## Defects no rule targets yet

| Defect | What was planted | `FAIL` | `WARN` | Missed | Cloud filter caught |
| --- | --- | --- | --- | --- | --- |
| Unmarked cloud | 10–50% cloud that the cloud mask does not show | 0 | 0 | 25 | 0 |
| Zero-filled gap | 3–50% of pixels lost but stored as 0, not as missing | 0 | 0 | 25 | 0 |
| Shifted band | one band's image moved 1–5 pixels, coordinates unchanged | 0 | 0 | 25 | 0 |
| Stripes | every 8th row 10–50% too dark in one band | 0 | 0 | 25 | 0 |
| Wrong brightness | one band 10–30% too bright or too dark | 0 | 0 | 25 | 0 |
| Swapped bands | red and green files exchanged | 0 | 0 | 25 | 0 |

## Method

- 25 tiles per defect and 200 good tiles, each 240 × 240 pixels, all S30.
- "Caught" means `WARN` or `FAIL`. "Missed" means `PASS`.
- Severity is drawn at random from the range shown. Impossible values and saturation favour small
  amounts. Ranges start below the `WARN` limits on purpose, so mild defects can be missed.
- Good tiles have 0–20% cloud and 0–3% missing pixels. Cloud shadow comes on top of the cloud.
- Tiles with other defects have at most 10% cloud and 2% missing pixels, so that natural cloud
  does not get the credit.
- The definitions were fixed before the first run, and the default policy was not changed.
- Simulated land has no water, snow, haze or steep terrain, where false alarms are most likely.

Repeat it with `python scripts/evaluate.py`. The seeds are fixed. Every case is in
[accuracy.json](accuracy.json).
