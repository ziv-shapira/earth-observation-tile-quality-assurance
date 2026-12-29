"""Plant damage of known size in a copy of a real tile and see what the seasonal check (R9) says.

python scripts/season_damage.py data/france 2026189 out/damage

The folder holds the tile and the earlier ones. The originals are not changed. To save memory, the
test uses the central quarter of each tile, 55 km wide.
"""

import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

from eoqa import season
from eoqa.granule import find_granules
from eoqa.policy import load_policy

ROOT = Path(__file__).resolve().parents[1]
KINDS = {  # new greenness (NDVI) of damaged land, from the old one
    "stripped bare": lambda ndvi: np.full_like(ndvi, 0.1),
    "half the greenness lost": lambda ndvi: ndvi * 0.5,
    "a quarter of the greenness lost": lambda ndvi: ndvi * 0.75,
    "unusually green": lambda ndvi: np.full_like(ndvi, 0.9),
}
SIZES = (5, 10, 20, 30, 50)  # percentage of the clear land
PLACES = 3
WINDOW = Window(915, 915, 1830, 1830)
SEED = 50_000_000


def choose(shape: str, percent: float, land: np.ndarray, rng) -> np.ndarray:
    """The damaged pixels: one round patch, or squares of 10 x 10 pixels (300 m)."""
    height, width = land.shape
    if shape == "one patch":
        row, column = rng.integers(height), rng.integers(width)
        rows, columns = np.ogrid[:height, :width]
        rank = ((rows - row) ** 2 + (columns - column) ** 2).astype(np.float32)
    else:
        cells = rng.random((height // 10 + 1, width // 10 + 1), np.float32)
        rank = np.kron(cells, np.ones((10, 10), np.float32))[:height, :width]
    return land & (rank <= np.quantile(rank[land][::7], percent / 100))


def crop(granule, folder: Path) -> None:
    for name in season._layers(granule):
        with rasterio.open(granule.layers[name]) as src:
            values = src.read(1, window=WINDOW)
            profile = {
                "driver": "GTiff", "count": 1, "dtype": values.dtype, "nodata": src.nodata,
                "height": values.shape[0], "width": values.shape[1], "crs": src.crs,
                "transform": src.window_transform(WINDOW),
            }  # fmt: skip
        with rasterio.open(folder / granule.layers[name].name, "w", **profile) as dst:
            dst.write(values, 1)


def main(folder: Path, day: str, out: Path) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        results = test(folder, day, Path(temporary))
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{folder.name}.json"
    path.write_text(json.dumps(results, indent=1) + "\n", "utf-8")


def test(folder: Path, day: str, temporary: Path) -> list[dict]:
    policy = load_policy(ROOT / "policies" / "default.toml")
    for name in ("earlier", "tile", "damaged"):
        (temporary / name).mkdir()
    for granule in find_granules(folder)[0]:
        crop(granule, temporary / ("tile" if f".{day}T" in granule.id else "earlier"))
    baseline = season.Baseline(temporary / "earlier", policy)
    tile = find_granules(temporary / "tile")[0][0]
    ndvi, land, _ = season._greenness(tile, policy)
    names = season._layers(tile)
    copies = {n: temporary / "damaged" / tile.layers[n].name for n in names[:2]}
    copies[names[2]] = tile.layers[names[2]]
    damaged_tile = replace(tile, folder=temporary / "damaged", layers=copies)
    layers = {}
    for name in names[:2]:
        with rasterio.open(tile.layers[name]) as src:
            layers[name], profile = src.read(1), src.profile
    total = layers[names[0]].astype(np.float32) + layers[names[1]]
    everywhere = np.ones(land.shape, bool)
    rng = np.random.default_rng(SEED)
    results = []

    def run(kind, shape, percent, damaged, new):
        brightness = total[damaged]
        for name, share in zip(names[:2], ((1 - new) / 2, (1 + new) / 2), strict=True):
            values = layers[name].copy()
            values[damaged] = np.maximum(np.rint(brightness * share), 1)
            with rasterio.open(copies[name], "w", **profile) as dst:
                dst.write(values, 1)
        result, flagged, _ = baseline.check(damaged_tile, everywhere)
        size = int(damaged.sum())
        results.append(
            {
                "tile": tile.id,
                "kind": kind,
                "shape": shape,
                "damaged_pct": round(100 * size / int(land.sum()), 2),
                "planned_pct": percent,
                "status": result.status,
                "measured_pct": result.measured_pct,
                "noticed_pct": round(100 * int(flagged[damaged].sum()) / max(size, 1), 1),
            }
        )
        print(json.dumps(results[-1]), flush=True)

    nothing = np.zeros(land.shape, bool)
    run("none", "none", 0, nothing, ndvi[nothing])
    specks = nothing.copy()
    for row in range(2):
        for column in range(2):
            specks[row::4, column::4] = True
    specks &= land
    run("stripped bare", "specks of 2 x 2 pixels", 25, specks, np.full(specks.sum(), 0.1))
    places = [("one patch", s) for s in SIZES for _ in range(PLACES)]
    places += [("scattered fields", s) for s in SIZES] + [("everywhere", 100)]
    for shape, percent in places:
        damaged = land if percent == 100 else choose(shape, percent, land, rng)
        for kind, change in KINDS.items():
            run(kind, shape, percent, damaged, change(ndvi[damaged]))

    return results


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
