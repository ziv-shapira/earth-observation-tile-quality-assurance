"""Move copies of a real tile by known distances and see what the shift check (R8) measures.

python scripts/shift_test.py data/france 2026189 out/shift

The folder holds the tile and the earlier ones. The originals are not changed.
"""

import json
import math
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import rasterio

from eoqa.granule import find_granules
from eoqa.policy import DEFAULT_POLICY, load_policy
from eoqa.season import NEAR_INFRARED, RED, Baseline
from eoqa.shift import check_shift

DISTANCES = (0, 0.25, 0.4, 0.6, 0.9, 1.1, 2, 5, 20)  # pixels
DIRECTIONS = 2  # random directions for each distance
SEED = 70_000_000


def moved(data: np.ndarray, down: float, right: float) -> np.ndarray:
    """Move an image, mixing neighbouring pixels. Pixels mixed with missing ones go missing."""
    values, missing = data.astype(np.float32), data == -9999
    for axis, distance in ((0, down), (1, right)):
        whole = math.floor(distance)
        part = distance - whole
        values = (1 - part) * np.roll(values, whole, axis) + part * np.roll(values, whole + 1, axis)
        missing = np.roll(missing, whole, axis) | np.roll(missing, whole + 1, axis)
    return np.where(missing, -9999, np.round(values)).astype(np.int16)


def main(folder: Path, day: str, out: Path) -> None:
    baseline = Baseline(folder, load_policy(DEFAULT_POLICY))
    tile = next(g for g in find_granules(folder)[0] if f".{day}T" in g.id)
    bands = {"red": RED, "near infrared": NEAR_INFRARED[tile.product]}
    rng, results = np.random.default_rng(SEED), []
    cases = [("both", d) for d in DISTANCES for _ in range(DIRECTIONS if d else 1)]
    cases += [("near infrared", d) for d in (0.9, 2) for _ in range(DIRECTIONS)]
    with tempfile.TemporaryDirectory() as temporary:
        for which, distance in cases:
            angle = rng.uniform(0, 2 * math.pi)
            down, right = distance * math.sin(angle), distance * math.cos(angle)
            layers = dict(tile.layers)
            for name, band in bands.items():
                if which not in ("both", name):
                    continue
                layers[band] = Path(temporary) / tile.layers[band].name
                with rasterio.open(tile.layers[band]) as src:
                    data, grid = src.read(1), {"crs": src.crs, "transform": src.transform}
                with rasterio.open(
                    layers[band], "w", driver="GTiff", dtype="int16", count=1,
                    height=data.shape[0], width=data.shape[1], nodata=-9999, **grid,
                ) as dst:  # fmt: skip
                    dst.write(moved(data, down, right), 1)
            check, used = check_shift(replace(tile, layers=layers), baseline)
            results.append(
                {
                    "tile": tile.id, "moved_bands": which, "planted_px": distance,
                    "down": round(down, 2), "right": round(right, 2),
                    "status": check.status, "measured_px": check.measured_px,
                    "detail": check.detail, "earlier_tiles": len(used),
                }
            )  # fmt: skip
            print(json.dumps(results[-1]), flush=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{folder.name}.json").write_text(json.dumps(results, indent=1) + "\n", "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
