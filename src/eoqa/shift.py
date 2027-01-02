"""Rule R8: does the image sit where earlier tiles of the same place say it should?

Edges in the land, such as roads and field borders, stay put while crops change. So R8 compares
edges, in windows spread over the tile, and finds the movement that lines them up best.
"""

import math

import numpy as np
import rasterio
from rasterio.errors import RasterioError
from rasterio.windows import Window

from imageqa.checks import FAIL, NOT_RUN, PASS, WARN, Check

from .granule import Granule, utm_zone
from .policy import Policy
from .rules import any_bit
from .season import NEAR_INFRARED, RED, Baseline, tile_date

WINDOW = 256  # pixels along each side
WINDOWS_ACROSS = 6
MIN_WINDOWS = 5  # fewer clear windows than this say nothing about a tile
MAX_HIDDEN = 0.1  # share of a window that may be missing, cloud, shadow or water
MIN_MATCH = 0.2  # correlation between edges below which two windows do not match
MAX_EARLIER = 5
REACH = 64  # largest movement looked for, in pixels
DAYS_PER_YEAR = 365.2425

_TAPER = np.outer(np.hanning(WINDOW), np.hanning(WINDOW)).astype(np.float32)


def _edges(values: np.ndarray, hidden: np.ndarray) -> np.ndarray:
    """How sharply brightness changes at each pixel, without the borders of hidden areas."""
    values = np.where(hidden, np.median(values[~hidden]), values)
    down, right = np.gradient(np.log(values))
    edges = np.hypot(down, right)
    near = hidden.copy()
    near[1:] |= hidden[:-1]
    near[:-1] |= hidden[1:]
    near[:, 1:] |= hidden[:, :-1]
    near[:, :-1] |= hidden[:, 1:]
    edges[near] = np.median(edges)
    edges = np.minimum(edges, np.quantile(edges, 0.98))  # a few bright roofs must not decide
    return ((edges - edges.mean()) * _TAPER).astype(np.float32)


def _windows(granule: Granule, policy: Policy) -> tuple[dict, tuple]:
    """Edges per (band, row, column) of every clear window, and the grid."""
    bits, found = policy.product.fmask, {}
    hide = (*bits.cloud_bits, *bits.shadow_bits, *bits.water_bits)
    near = NEAR_INFRARED[granule.product]
    with (
        rasterio.open(granule.layers["Fmask"]) as mask,
        rasterio.open(granule.layers[RED]) as red,
        rasterio.open(granule.layers[near]) as infrared,
    ):
        grid = (utm_zone(mask.crs), mask.transform, mask.shape)
        if any((utm_zone(s.crs), s.transform, s.shape) != grid for s in (red, infrared)):
            raise ValueError("layers are on different grids")
        starts = [
            np.unique(np.linspace(0, side - WINDOW, min(WINDOWS_ACROSS, side // WINDOW), dtype=int))
            for side in mask.shape
        ]
        for row in starts[0]:
            for column in starts[1]:
                window = Window(int(column), int(row), WINDOW, WINDOW)
                fmask = mask.read(1, window=window).astype(np.uint8)
                covered = (fmask == bits.fill_value) | any_bit(fmask, hide)
                if covered.mean() > MAX_HIDDEN:
                    continue
                for name, source in (("red", red), ("near infrared", infrared)):
                    values = source.read(1, window=window).astype(np.float32)
                    hidden = covered | (values <= 0)  # the missing-pixel value is negative
                    if hidden.mean() <= MAX_HIDDEN:
                        found[name, int(row), int(column)] = _edges(values, hidden)
    return found, grid


def _movement(now: np.ndarray, before: np.ndarray) -> tuple[float, float] | None:
    """Rows and columns the first window has moved, or None if the two do not match."""
    size = math.sqrt(float((now**2).sum()) * float((before**2).sum()))
    if size == 0:
        return None
    product = np.fft.rfft2(now) * np.conj(np.fft.rfft2(before))
    match = np.roll(np.fft.irfft2(product, s=now.shape), (REACH, REACH), axis=(0, 1)) / size
    match = match[: 2 * REACH + 1, : 2 * REACH + 1]
    row, column = np.unravel_index(match.argmax(), match.shape)
    if match[row, column] < MIN_MATCH or {row, column} & {0, 2 * REACH}:
        return None

    def between(before, peak, after):  # top of the parabola through three points
        return 0.5 * (before - after) / (before - 2 * peak + after)

    return (
        row - REACH + between(*match[row - 1 : row + 2, column]),
        column - REACH + between(*match[row, column - 1 : column + 2]),
    )


def _nearest_in_season(tile: Granule, baseline: Baseline) -> list[Granule]:
    """Tiles of the same place taken earlier, those from the same time of year first."""
    ranked, seen = [], set()
    for earlier in baseline.granules:
        days = (tile_date(tile) - tile_date(earlier)).total_seconds() / 86400
        if earlier.tile != tile.tile or days <= 0 or earlier.id in seen:
            continue
        seen.add(earlier.id)
        off_season = abs(days - round(days / DAYS_PER_YEAR) * DAYS_PER_YEAR)
        ranked.append((off_season, days, earlier.id, earlier))
    return [entry[-1] for entry in sorted(ranked, key=lambda entry: entry[:3])]


def check_shift(tile: Granule, baseline: Baseline) -> tuple[Check, list[dict]]:
    """R8. Returns the check and the earlier tiles that were used."""
    policy = baseline.policy
    limits = policy.r8
    earlier_tiles = _nearest_in_season(tile, baseline)
    if len(earlier_tiles) < limits.min_tiles:
        detail = f"needs {limits.min_tiles} earlier tiles, found {len(earlier_tiles)}"
        return Check("R8", NOT_RUN, detail), []

    now, (zone, transform, shape) = _windows(tile, policy)
    movements, unmatched, used = {}, 0, []
    for earlier in earlier_tiles:
        if len(used) + unmatched == MAX_EARLIER:
            break
        try:
            before, (other_zone, other, other_shape) = _windows(earlier, policy)
            inputs = baseline.inputs(earlier)
        except (RasterioError, OSError, ValueError):
            continue  # one bad file must not stop the batch; "used" shows what counted
        if (other_zone, other_shape, other.a, other.e) != (zone, shape, transform.a, transform.e):
            continue
        # Coordinates can be wrong as well as the image, so count a difference in origin too.
        origin = (
            (other.f - transform.f) / transform.a,
            (transform.c - other.c) / transform.a,
        )
        medians, comparable = {}, False
        for band in ("red", "near infrared"):
            pairs = [(now[key], before[key]) for key in now if key[0] == band and key in before]
            if len(pairs) < MIN_WINDOWS:
                continue
            comparable = True
            found = [m for pair in pairs if (m := _movement(*pair))]
            if len(found) >= max(MIN_WINDOWS, len(pairs) / 2):
                medians[band] = np.median(found, axis=0) + origin
        if medians:
            used.append({"granule_id": earlier.id, "inputs": inputs})
            for band, moved in medians.items():
                movements.setdefault(band, []).append(moved)
        elif comparable:
            unmatched += 1

    if unmatched >= limits.min_tiles and unmatched > len(used):
        detail = f"the image does not line up with {unmatched} earlier tiles"
        return Check("R8", WARN, detail), used
    judged = {b: np.median(m, axis=0) for b, m in movements.items() if len(m) >= limits.min_tiles}
    if not judged:
        detail = f"too little clear land in common with {limits.min_tiles} earlier tiles"
        return Check("R8", NOT_RUN, detail), used
    band, (down, right) = max(judged.items(), key=lambda item: math.hypot(*item[1]))
    pixels = round(math.hypot(down, right), 2)
    status = FAIL if pixels > limits.fail_px else WARN if pixels > limits.warn_px else PASS
    detail = f"shift against {len(used)} earlier tiles, largest in {band}"
    return Check(
        "R8", status, detail, measured_px=pixels, warn_px=limits.warn_px, fail_px=limits.fail_px
    ), used
