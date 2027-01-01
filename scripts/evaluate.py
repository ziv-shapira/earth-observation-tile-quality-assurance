"""Plant known defects in simulated tiles and measure what the check catches.

Fix the definitions below before a run, and do not tune them to its results. After changing a
rule, use new seeds (--seed), so that the rule is not judged on tiles it was designed on.
Writes docs/accuracy.md and docs/accuracy.json.
"""

import argparse
import json
import math
import os
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import Affine

from eoqa.batch import run_batch
from eoqa.policy import DEFAULT_POLICY, load_policy
from eoqa.synth import BANDS, UTM_36N_WITHOUT_EPSG, _scene, _write_layers, granule_id

ROOT = Path(__file__).resolve().parents[1]
SIZE = 240
BASELINE_CLOUD_PCT = 20

# name: (what is planted, the rule that targets it)
DEFECTS = {
    "heavy cloud": ("30–90% of the tile is cloud, correctly marked in the cloud mask", "R6"),
    "gap": ("3–50% of pixels missing, marked as missing", "R3"),
    "impossible values": ("0.01–5% of pixels negative or above 100% reflectance", "R4"),
    "saturation": ("0.1–10% of pixels saturated", "R5"),
    "missing band": ("one required file absent", "R1"),
    "cut-off file": ("one file truncated to 10–90% of its length", "R1"),
    "wrong map zone": ("neighbouring UTM zone in every file", "R2"),
    "band on another grid": ("one band's coordinates moved by one pixel", "R2"),
    "conflicting copy": ("same tile ID as another tile, different pixels", "R7"),
    "repeated tile": ("exact copy of another tile under a new date", "R7"),
    "unmarked cloud": ("10–50% cloud that the cloud mask does not show", None),
    "zero-filled gap": ("3–50% of pixels lost but stored as 0, not as missing", "R11"),
    "shifted band": ("one band's image moved 1–5 pixels, coordinates unchanged", None),
    "stripes": ("every 8th row 10–50% too dark in one band", "R10"),
    "irregular stripes": (
        "rows or columns 2–20% too dark or bright, 1–3 lines wide, every 5–40 lines",
        "R10",
    ),
    "wide stripes": (
        "rows or columns 5–20% too dark or bright, 4–8 lines wide, every 20–60 lines",
        "R10",
    ),
    "zeros in one band": ("3–50% of pixels lost and stored as 0 in one band only", "R12"),
    "small gap in one band": ("a square of 0.01–1% of pixels stored as 0 in one band only", "R12"),
    "wrong brightness": ("one band 10–30% too bright or too dark", None),
    "single strip": (
        "one strip, 2–40 pixels wide and up to 12° tilted, 10–40% too dark or bright in one band",
        "R14",
    ),
    "swapped bands": ("the files of any two bands exchanged", "R13"),
}


def log_uniform(rng, low, high):
    return math.exp(rng.uniform(math.log(low), math.log(high)))


def some_pixels(rng, layers, share):
    """Random pixels among those that are neither missing, cloud nor shadow."""
    clear = np.flatnonzero((layers["Fmask"] != 255) & (layers["Fmask"] & 0b1010 == 0))
    count = min(max(1, round(share * layers["Fmask"].size)), clear.size)
    return rng.choice(clear, count, replace=False)


def build(folder: Path, kind: str, seed: int) -> tuple[str, float]:
    """Write one case. Returns the ID of the tile to judge and its cloud share in percent."""
    rng = np.random.default_rng(seed)
    # Good tiles may be fairly cloudy. Other defects get a tile that is clean without them.
    cloud = rng.uniform(0, 0.20 if kind == "good" else 0.10)
    missing = rng.uniform(0, 0.03 if kind == "good" else 0.02)
    if kind == "heavy cloud":
        cloud = rng.uniform(0.30, 0.90)
    elif kind == "gap":
        missing = rng.uniform(0.03, 0.50)
    elif kind == "unmarked cloud":
        cloud = rng.uniform(0.10, 0.50)
    layers = _scene(seed, SIZE, BANDS, cloud, missing)
    band = str(rng.choice(BANDS))
    data, valid = layers[band], layers["Fmask"] != 255
    crs, gid = UTM_36N_WITHOUT_EPSG, granule_id(1)

    if kind == "impossible values":
        chosen = some_pixels(rng, layers, log_uniform(rng, 0.0001, 0.05))
        data.reshape(-1)[chosen] = rng.choice([-2000, 15000], chosen.size)
    elif kind == "saturation":
        data.reshape(-1)[some_pixels(rng, layers, log_uniform(rng, 0.001, 0.10))] = 12000
    elif kind == "missing band":
        del layers[band]
    elif kind == "wrong map zone":
        crs = f"EPSG:{rng.choice([32635, 32637])}"
    elif kind == "unmarked cloud":
        layers["Fmask"][valid] &= 0b11110001
    elif kind in ("zero-filled gap", "zeros in one band"):
        lost = np.zeros_like(valid)
        lost[:, : round(rng.uniform(0.03, 0.50) * SIZE)] = True
        for name in BANDS if kind == "zero-filled gap" else (band,):
            layers[name][lost & valid] = 0
    elif kind == "small gap in one band":
        side = max(1, round(math.sqrt(log_uniform(rng, 0.0001, 0.01)) * SIZE))
        row, column = rng.integers(0, SIZE - side, 2)
        lost = np.zeros_like(valid)
        lost[row : row + side, column : column + side] = True
        data[lost & valid] = 0
    elif kind == "shifted band":
        moved = np.roll(data, int(rng.integers(1, 6)), axis=int(rng.integers(0, 2)))
        layers[band] = np.where(valid, np.where(moved == -9999, data, moved), -9999)
    elif kind == "stripes":
        rows = np.zeros_like(valid)
        rows[::8] = True
        data[rows & valid] = (data[rows & valid] * (1 - rng.uniform(0.1, 0.5))).astype(np.int16)
    elif kind in ("irregular stripes", "wide stripes"):
        wide = kind == "wide stripes"
        every = int(rng.integers(20, 61) if wide else rng.integers(5, 41))
        width = int(rng.integers(4, 9) if wide else rng.integers(1, 4))
        lines = np.zeros_like(valid)
        lines[np.arange(SIZE) % every < min(width, every - 1)] = True
        lines = lines if rng.random() < 0.5 else lines.T
        gain = 1 + rng.choice([-1, 1]) * rng.uniform(0.05 if wide else 0.02, 0.20)
        data[lines & valid] = (data[lines & valid] * gain).astype(np.int16)
    elif kind == "single strip":
        tilt = math.tan(math.radians(rng.uniform(-12, 12)))
        rows, columns = np.arange(SIZE)[:, None], np.arange(SIZE)[None, :]
        left = rng.uniform(0.3, 0.6) * SIZE + tilt * (rows - SIZE / 2)
        place = (columns >= left) & (columns < left + int(rng.integers(2, 41))) & valid
        gain = 1 + rng.choice([-1, 1]) * rng.uniform(0.1, 0.4)
        data[place] = (data[place] * gain).astype(np.int16)
    elif kind == "wrong brightness":
        gain = 1 + rng.choice([-1, 1]) * rng.uniform(0.1, 0.3)
        data[valid] = (data[valid] * gain).astype(np.int16)
    elif kind == "swapped bands":
        first, second = (str(name) for name in rng.choice(BANDS, 2, replace=False))
        layers[first], layers[second] = layers[second], layers[first]
    elif kind == "repeated tile":
        gid = granule_id(2)
        _write_layers(folder / "original", granule_id(1), layers, BANDS, crs)
    elif kind == "conflicting copy":
        other = _scene(seed + 500_000, SIZE, BANDS, cloud, missing)
        _write_layers(folder / "original", gid, other, BANDS, crs)

    _write_layers(folder / "tile", gid, layers, BANDS, crs)
    path = folder / "tile" / f"{gid}.{band}.tif"
    if kind == "cut-off file":
        os.truncate(path, int(path.stat().st_size * rng.uniform(0.1, 0.9)))
    elif kind == "band on another grid":
        with rasterio.open(path, "r+") as dst:
            dst.transform = dst.transform * Affine.translation(1, 0)

    marked = (layers["Fmask"] != 255) & (layers["Fmask"] & 0b10 != 0)
    return gid, 100 * marked.sum() / max(1, valid.sum())


def judge(case: tuple[str, int]) -> dict:
    kind, seed = case
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        gid, cloud_pct = build(root / "in", kind, seed)
        run_batch(root / "in", root / "out", load_policy(DEFAULT_POLICY))
        records = [json.loads(p.read_text("utf-8")) for p in (root / "out" / "records").iterdir()]
        record = next(
            r for r in records
            if r["granule_id"] == gid and r["provenance"]["source_folder"] == "tile"
        )  # fmt: skip
    return {
        "kind": kind,
        "seed": seed,
        "status": record["status"],
        "reasons": record["reasons"],
        "baseline_flagged": bool(cloud_pct > BASELINE_CLOUD_PCT),
    }


def interval(hits: int, total: int) -> tuple[float, float]:
    """95% Wilson score interval, in percent."""
    z, p = 1.96, hits / total
    centre = p + z * z / (2 * total)
    spread = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return tuple(100 * max(0, x) / (1 + z * z / total) for x in (centre - spread, centre + spread))


def rate(hits: int, total: int) -> str:
    low, high = interval(hits, total)
    share = 100 * hits / total
    shown = f"{share:.1f}" if 0 < share < 1 else f"{share:.0f}"
    return f"{hits} of {total} ({shown}%, 95% interval {low:.0f}–{high:.0f}%)"


def write_results(cases: list[dict], per_defect: int, good: int, out: Path) -> str:
    def flagged(rows):
        return sum(r["status"] != "PASS" for r in rows)

    def simple(rows):
        return sum(r["baseline_flagged"] for r in rows)

    groups = {
        target: [r for r in cases if r["kind"] != "good" and bool(DEFECTS[r["kind"]][1]) is target]
        for target in (True, False)
    }
    clean = [r for r in cases if r["kind"] == "good"]

    def table(target):
        rows = ["| Defect | What was planted | `FAIL` | `WARN` | Missed | Cloud filter caught |",
                "| --- | --- | --- | --- | --- | --- |"]  # fmt: skip
        for kind, (planted, rule) in DEFECTS.items():
            if bool(rule) is target:
                mine = [r for r in cases if r["kind"] == kind]
                n = Counter(r["status"] for r in mine)
                rows.append(
                    f"| {kind.capitalize()} | {planted} | {n['FAIL']} | {n['WARN']} "
                    f"| {n['PASS']} | {simple(mine)} |"
                )
        return "\n".join(rows)

    blocked = sum(r["status"] == "FAIL" for r in clean)
    text = f"""# Accuracy on simulated tiles

The check caught {rate(flagged(groups[True]), len(groups[True]))} of the defects its rules target,
and {rate(flagged(groups[False]), len(groups[False]))} of the defects no rule targets yet.
It flagged {rate(flagged(clean), len(clean))} of the good tiles by mistake:
{blocked} blocked, the rest sent for review.

**This is not real-world accuracy.** The tiles are simulated, and the mix and severity of defects
were chosen for this test. It shows which kinds of defect the rules can and cannot see.

A cloud filter that rejects tiles with more than {BASELINE_CLOUD_PCT}% cloud caught
{rate(simple(groups[True]), len(groups[True]))} of the targeted defects and
{rate(simple(groups[False]), len(groups[False]))} of the others.
It flagged {rate(simple(clean), len(clean))} of the good tiles.

## Defects the rules target

{table(True)}

## Defects no rule targets yet

{table(False)}

## Method

- {per_defect} tiles per defect and {good} good tiles, each {SIZE} × {SIZE} pixels, all S30.
- "Caught" means `WARN` or `FAIL`. "Missed" means `PASS`.
- Severity is drawn at random from the range shown. Impossible values and saturation favour small
  amounts. Ranges start below the `WARN` limits on purpose, so mild defects can be missed.
- Good tiles have 0–20% cloud and 0–3% missing pixels. Cloud shadow comes on top of the cloud.
- Tiles with other defects have at most 10% cloud and 2% missing pixels, so that natural cloud
  does not get the credit.
- The rules, limits and defect definitions were fixed before this run, on tiles with new seeds.
- This is the sixth run. The first missed zero-filled gaps and stripes, so R11 and R10 were added.
  The second showed that R10 missed stripes wider than one line, so it was extended to five.
  The third missed every tile with zeros in one band, so R12 was added.
  The fourth missed 24 of 25 tiles with red and green swapped, so R13 was added.
  A test on real tiles then showed that single strips were missed, so R14 was added.
  Those rows show progress on known weaknesses, not a blind test.
- Swapped bands can now be any two, not only red and green. Simulated land follows the same order
  of brightness that R13 looks for, so that row is an easy test. Real land varies more.
- Small gaps in one band are a harder variant. R12 ignores zeros that
  do not form a solid patch of 3 × 3 pixels, because single zeros are normal over dark water.
- Wide stripes are a harder variant too. Those 6 to 8 lines wide are beyond
  what R10 looks for.
- These tiles are small. A full tile is 15 times as wide, so R14 has more land to judge by there.
- Simulated land has no water, snow, haze or steep terrain, where false alarms are most likely.

Repeat it with `python scripts/evaluate.py`. The seeds are fixed. Every case is in
[accuracy.json](accuracy.json).
"""
    out.mkdir(parents=True, exist_ok=True)
    (out / "accuracy.md").write_text(text, encoding="utf-8", newline="\n")
    lines = ",\n".join(json.dumps(r) for r in cases)
    (out / "accuracy.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8", newline="\n")
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-defect", type=int, default=25)
    parser.add_argument("--good", type=int, default=200)
    parser.add_argument("--seed", type=int, default=100_000_000, help="first seed")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--out", type=Path, default=ROOT / "docs")
    args = parser.parse_args()
    plan = [("good", args.seed + 100_000 + n) for n in range(args.good)]
    for index, kind in enumerate(DEFECTS, 2):
        plan += [(kind, args.seed + index * 100_000 + n) for n in range(args.per_defect)]
    with ProcessPoolExecutor(args.workers) as pool:
        cases = []
        for number, case in enumerate(pool.map(judge, plan, chunksize=4), 1):
            cases.append(case)
            if number % 100 == 0:
                print(f"{number} of {len(plan)}", flush=True)
    print(write_results(cases, args.per_defect, args.good, args.out))


if __name__ == "__main__":
    main()
