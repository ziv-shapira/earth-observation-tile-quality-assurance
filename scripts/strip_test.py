"""Plant one faulty strip at a time in copies of a real tile and see which rules notice.

python scripts/strip_test.py data/real 2026296 out/strips

The tile needs all its bands. The originals are not changed. Finished cases are kept, so it is
safe to run again.
"""

import json
import math
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import rasterio

from eoqa.bands import check_band_order
from eoqa.granule import find_granules
from eoqa.policy import DEFAULT_POLICY, load_policy
from eoqa.rules import FAIL, WARN, check_pixels
from eoqa.strips import check_strips

WIDTHS = (2, 5, 20, 100)  # pixels
TILTS = (0, 10)  # degrees from the tile's columns
SEED = 90_000_000
# name: (only the red band?, what the values are multiplied by)
FAULTS = {
    "marked as missing": (False, None),
    "zeros in every band": (False, 0),
    "zeros in one band": (True, 0),
    "one band 10% darker": (True, 0.9),
    "one band 30% darker": (True, 0.7),
    "one band 30% brighter": (True, 1.3),
    "every band 30% darker": (False, 0.7),
}


def strip(shape: tuple, width: int, tilt: int, middle: float) -> np.ndarray:
    """A strip from the top edge to the bottom edge, centred at the given share of the width."""
    rows, columns = np.arange(shape[0])[:, None], np.arange(shape[1])[None, :]
    left = middle * shape[1] + math.tan(math.radians(tilt)) * (rows - shape[0] / 2)
    left = np.round(left - width / 2)
    return (columns >= left) & (columns < left + width)


def main(folder: Path, day: str, out: Path) -> None:
    policy = load_policy(DEFAULT_POLICY)
    tile = next(g for g in find_granules(folder)[0] if f".{day}T" in g.id)
    bands = policy.product.required_bands[tile.product]
    out.mkdir(parents=True, exist_ok=True)
    saved = out / f"{tile.id}.json"
    results = json.loads(saved.read_text("utf-8")) if saved.exists() else []
    done = {(r["fault"], r["width"], r["tilt"]) for r in results}
    with tempfile.TemporaryDirectory() as temporary:
        layers, grids = {}, {}
        for name in (*bands, "Fmask"):
            layers[name] = Path(temporary) / f"{name}.tif"
            with rasterio.open(tile.layers[name]) as src:
                grids[name] = {"crs": src.crs, "transform": src.transform, "nodata": src.nodata}
                write(layers[name], src.read(1), grids[name])
        copy = replace(tile, layers=layers)

        def judge(fault, width, tilt):
            result = check_pixels(copy, policy)
            order = check_band_order(result.samples, result.land, policy.r13.warn_pct)
            single, _ = check_strips(result.lines, result.clear, policy.r14.warn_pct)
            checks = [*result.checks, order, single]
            return {
                "fault": fault, "width": width, "tilt": tilt,
                "flags": {c.rule: c.status for c in checks if c.status in (WARN, FAIL)},
                "measured_pct": {c.rule: c.measured_pct for c in checks},
            }  # fmt: skip

        for fault, width, tilt in [
            ("none", 0, 0),
            *((f, w, t) for f in FAULTS for t in TILTS for w in WIDTHS),
        ]:
            if (fault, width, tilt) in done:
                continue
            changed = {}
            if fault != "none":
                red_only, factor = FAULTS[fault]
                # The same place for every kind of fault, so that they can be compared.
                middle = np.random.default_rng(SEED + 100 * tilt + width).uniform(0.25, 0.75)
                fmask = read(layers["Fmask"])
                place = strip(fmask.shape, width, tilt, middle) & (fmask != 255)
                for name in ("B04",) if red_only else bands:
                    data = read(layers[name])
                    changed[name] = data.copy()
                    here = place & (data != -9999)
                    data[here] = -9999 if factor is None else np.round(data[here] * factor)
                    write(layers[name], data, grids[name])
                if factor is None:
                    changed["Fmask"] = fmask.copy()
                    fmask[place] = 255
                    write(layers["Fmask"], fmask, grids["Fmask"])
            results.append(judge(fault, width, tilt))
            for name, data in changed.items():
                write(layers[name], data, grids[name])
            saved.write_text(json.dumps(results, indent=1) + "\n", "utf-8")
            print(fault, width, tilt, results[-1]["flags"], flush=True)


def read(path: Path) -> np.ndarray:
    with rasterio.open(path) as src:
        return src.read(1)


def write(path: Path, data: np.ndarray, grid: dict) -> None:
    with rasterio.open(
        path, "w", driver="GTiff", dtype=data.dtype, count=1,
        height=data.shape[0], width=data.shape[1], **grid,
    ) as dst:  # fmt: skip
        dst.write(data, 1)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
