"""Rule R9: does the land look unusual for the time of year?

For every pixel, the baseline is the range of greenness (NDVI) seen within a few weeks of the
same date in earlier years. Floods, fires and harvests are real change, so R9 never fails a tile.
"""

import hashlib
from datetime import datetime
from pathlib import Path

import numpy as np
import rasterio
from rasterio.errors import RasterioError

from .granule import Granule, find_granules, utm_zone
from .policy import Policy
from .rules import NOT_RUN, PASS, WARN, Check, any_bit

RED = "B04"  # in both products
NEAR_INFRARED = {"S30": "B8A", "L30": "B05"}
MIN_COVERAGE = 0.5  # share of the clear land that needs a baseline before R9 says anything
MIN_VEGETATED = 0.01  # with less of the land vegetated, a few fields would decide the result
DAYS_PER_YEAR = 365.2425


def _date(granule: Granule) -> datetime:
    return datetime.strptime(granule.time, "%Y%jT%H%M%S")


def years_before(tile: Granule, earlier: Granule, window_days: float) -> int | None:
    """How many years earlier, or None if it is not the same season of an earlier year."""
    days = (_date(tile) - _date(earlier)).total_seconds() / 86400
    years = round(days / DAYS_PER_YEAR)
    in_season = abs(days - years * DAYS_PER_YEAR) <= window_days
    return years if years >= 1 and in_season else None


def _layers(granule: Granule) -> tuple[str, str, str]:
    return RED, NEAR_INFRARED[granule.product], "Fmask"


def _greenness(granule: Granule, policy: Policy) -> tuple[np.ndarray, np.ndarray, tuple]:
    """NDVI, where it can be trusted (clear land), and the grid."""
    data, grids = [], []
    for layer in _layers(granule):
        with rasterio.open(granule.layers[layer]) as src:
            data.append(src.read(1))
            grids.append((utm_zone(src.crs), tuple(round(v, 3) for v in src.transform), src.shape))
    if len(set(grids)) > 1:
        raise ValueError("layers are on different grids")
    red, near, fmask = data
    bits = policy.product.fmask
    hidden = any_bit(fmask, (*bits.cloud_bits, *bits.shadow_bits, *bits.water_bits))
    # The missing-pixel value is negative, so this also leaves out missing pixels.
    usable = (red > 0) & (near > 0) & (fmask != bits.fill_value) & ~hidden
    red, near = red.astype(np.float32), near.astype(np.float32)
    ndvi = np.divide(near - red, near + red, out=np.zeros_like(red), where=usable)
    return ndvi, usable, grids[0]


def _without_thin_parts(flagged: np.ndarray) -> np.ndarray:
    """Keep only pixels that belong to a fully flagged square of 3 x 3 pixels (90 m).

    Small shifts between images flag lines one or two pixels wide along the edges of fields.
    """
    height, width = flagged.shape
    kept = np.zeros_like(flagged)
    if height < 3 or width < 3:
        return kept
    parts = [
        (slice(row, height - 2 + row), slice(column, width - 2 + column))
        for row in range(3)
        for column in range(3)
    ]
    whole = np.logical_and.reduce([flagged[part] for part in parts])
    for part in parts:
        kept[part] |= whole
    return kept


class Baseline:
    """Earlier tiles that new ones are compared with."""

    def __init__(self, root: Path, policy: Policy):
        self.policy = policy
        self.granules = [
            g for g in find_granules(root)[0]
            if g.version in policy.product.supported_versions
            and all(layer in g.layers for layer in _layers(g))
        ]  # fmt: skip
        self._hashes = {}

    def _inputs(self, granule: Granule) -> dict:
        key = (granule.folder, granule.id)
        if key not in self._hashes:
            self._hashes[key] = {}
            for layer in _layers(granule):
                with open(granule.layers[layer], "rb") as file:
                    digest = hashlib.file_digest(file, "sha256").hexdigest()
                self._hashes[key][layer] = {
                    "file": granule.layers[layer].name,
                    "sha256": digest,
                }
        return self._hashes[key]

    def check(self, tile: Granule, clear: np.ndarray) -> tuple[Check, np.ndarray, list[dict]]:
        """R9. Returns the check, the flagged pixels and the earlier tiles that were used."""
        limits = self.policy.r9
        flagged = np.zeros(clear.shape, bool)
        by_year, seen = {}, set()
        for earlier in self.granules:
            if earlier.tile != tile.tile or earlier.id in seen:
                continue
            if years := years_before(tile, earlier, limits.window_days):
                seen.add(earlier.id)
                by_year.setdefault(years, []).append(earlier)
        if len(by_year) < limits.min_years:
            need, found = limits.min_years, len(by_year)
            detail = f"needs tiles from this season in {need} earlier years, found {found}"
            return Check("R9", NOT_RUN, detail), flagged, []

        now, land, grid = _greenness(tile, self.policy)
        land &= clear
        low, high = (
            np.full(clear.shape, np.inf, np.float32),
            np.full(clear.shape, -np.inf, np.float32),
        )
        years_seen, used = np.zeros(clear.shape, np.uint8), []
        for earlier_tiles in by_year.values():
            this_year = np.zeros(clear.shape, bool)
            for earlier in earlier_tiles:
                try:
                    ndvi, usable, earlier_grid = _greenness(earlier, self.policy)
                    if earlier_grid != grid:
                        continue
                    inputs = self._inputs(earlier)
                except (RasterioError, OSError, ValueError):
                    continue  # one bad file must not stop the batch; "used" shows what counted
                np.minimum(low, ndvi, out=low, where=usable)
                np.maximum(high, ndvi, out=high, where=usable)
                this_year |= usable
                used.append({"granule_id": earlier.id, "inputs": inputs})
            years_seen += this_year

        known = land & (years_seen >= limits.min_years)
        n_land, n_known = int(land.sum()), int(known.sum())
        if n_known == 0 or n_known < MIN_COVERAGE * n_land:
            share = 100 * n_known / max(n_land, 1)
            detail = (
                f"only {share:.0f}% of the clear land was also clear in {limits.min_years} "
                f"earlier years, needs {100 * MIN_COVERAGE:.0f}%"
            )
            return Check("R9", NOT_RUN, detail), flagged, used
        vegetated = known & (np.maximum(now, high) >= limits.min_greenness)
        n_vegetated = int(vegetated.sum())
        if n_vegetated < MIN_VEGETATED * n_known:
            detail = f"under {100 * MIN_VEGETATED:g}% of the clear land is vegetated"
            return Check("R9", NOT_RUN, detail), flagged, used
        greener = vegetated & (now > high + limits.margin)
        browner = vegetated & (now < low - limits.margin)
        flagged = _without_thin_parts(greener) | _without_thin_parts(browner)
        pct = 100 * int(flagged.sum()) / n_vegetated
        status = WARN if pct > limits.warn_pct else PASS
        detail = f"of vegetated land is unusual for the season, against {len(used)} earlier tiles"
        return Check("R9", status, detail, round(pct, 4), limits.warn_pct), flagged, used
