"""Rules R1 to R7 and R10 to R12. Each returns a Check; none of them writes files.

R8 is in shift.py, R9 in season.py, R13 in bands.py and R14 in strips.py.
"""

import hashlib
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import rasterio
from rasterio.errors import RasterioError

from .granule import Granule, utm_zone
from .policy import Limits, Policy

PASS, WARN, FAIL, NOT_RUN = "PASS", "WARN", "FAIL", "NOT_RUN"
SEVERITY = {PASS: 0, WARN: 1, FAIL: 2}

PIXEL_RULES = ("R3", "R4", "R5", "R6", "R10", "R11", "R12")
OTHER_RULES = ("R8", "R9", "R13", "R14")  # in their own files; they read pixels too

MASK_BITS = {
    "missing": 0,
    "impossible_value": 1,
    "saturated": 2,
    "cloud": 3,
    "cloud_shadow": 4,
    "zero_filled": 5,  # in every band (R11) or in some (R12)
    "stripe": 6,
    "season": 7,
}

STRIPE_SAMPLES = 250  # pixels compared along each line
STRIPE_MIN_PIXELS = 30  # fewer clear pixels than this say nothing about a line
STRIPE_AGREEMENT = 0.6  # share of pixels that must change alike at a wide band's edge


@dataclass(frozen=True)
class Check:
    rule: str
    status: str
    detail: str
    measured_pct: float | None = None
    warn_pct: float | None = None
    fail_pct: float | None = None
    measured_px: float | None = None
    warn_px: float | None = None
    fail_px: float | None = None


@dataclass
class PixelResult:
    checks: list[Check]
    mask: np.ndarray
    clear: np.ndarray  # not missing, cloudy, saturated or impossible
    score: float
    content_sha256: str
    samples: dict[str, np.ndarray]  # some pixels of each band, for R13
    land: np.ndarray  # which of them are clear land
    lines: dict[str, tuple]  # some columns of every row and some rows of every column, for R14


def check_files(granule: Granule, policy: Policy) -> tuple[Check, dict]:
    """R1. Also returns the grid of every readable layer the rules need."""
    product = policy.product
    problems, grids = [], {}
    if granule.version not in product.supported_versions:
        problems.append(f"unsupported product version {granule.version}")
    for layer in (*product.required_bands[granule.product], "Fmask"):
        if layer not in granule.layers:
            problems.append(f"missing layer {layer}")
            continue
        try:
            with rasterio.open(granule.layers[layer]) as src:
                grids[layer] = (src.crs, src.transform, src.shape)
                dtype, count = src.dtypes[0], src.count
        except (RasterioError, OSError) as exc:
            problems.append(f"cannot open {layer}: {exc}")
            continue
        allowed = ("uint8", "int8") if layer == "Fmask" else ("int16",)
        if dtype not in allowed:
            problems.append(f"{layer} has type {dtype}, expected {' or '.join(allowed)}")
        if count != 1:
            problems.append(f"{layer} has {count} bands, expected 1")
    if problems:
        return Check("R1", FAIL, "; ".join(problems)), grids
    absent = [name for name in product.optional_layers if name not in granule.layers]
    if absent:
        return Check("R1", WARN, f"missing optional layers {', '.join(absent)}"), grids
    return Check("R1", PASS, "all layers present"), grids


def check_grid(granule: Granule, grids: dict, policy: Policy) -> Check:
    """R2."""
    found = defaultdict(list)  # problem -> layers that have it
    expected_zone, resolution = int(granule.tile[:2]), policy.product.resolution_m
    for layer, (crs, transform, _) in grids.items():
        zone = utm_zone(crs)
        if zone is None:
            found["not in UTM"].append(layer)
        elif zone != expected_zone:
            found[f"in UTM zone {zone}, but the tile ID says {expected_zone}"].append(layer)
        if (transform.a, transform.b, transform.d, transform.e) != (resolution, 0, 0, -resolution):
            found[f"not on a north-up {resolution:g} m grid"].append(layer)
    problems = [
        f"{'all layers' if len(layers) == len(grids) else ', '.join(layers)}: {problem}"
        for problem, layers in found.items()
    ]
    if len({(transform, shape) for _, transform, shape in grids.values()}) > 1:
        problems.append("layers are on different grids")
    return Check("R2", FAIL if problems else PASS, "; ".join(problems) or "grid matches tile ID")


def any_bit(values: np.ndarray, bits: tuple[int, ...]) -> np.ndarray:
    return (values & np.uint8(sum(1 << bit for bit in set(bits)))) != 0


def without_thin_parts(flagged: np.ndarray) -> np.ndarray:
    """Keep only pixels that belong to a fully flagged square of 3 x 3 pixels (90 m)."""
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


def _share(rule: str, what: str, bad: int, total: int, limits: Limits) -> Check:
    if total == 0:
        return Check(rule, NOT_RUN, f"no pixels to check for {what}")
    pct = 100 * bad / total
    status = FAIL if pct > limits.fail_pct else WARN if pct > limits.warn_pct else PASS
    return Check(rule, status, what, round(pct, 4), limits.warn_pct, limits.fail_pct)


def _row_jumps(values: np.ndarray, usable: np.ndarray, contrast: float) -> tuple:
    """Where brightness jumps from one row to the next.

    Returns, for each pair of neighbouring rows, the direction of a real jump (1, -1 or 0),
    whether most pixels agree on it, and whether there were enough pixels to judge.
    """
    usable = usable & (values > 0)
    logs = np.log(np.where(usable, values, 1).astype(np.float32))
    step = np.where(usable[1:] & usable[:-1], logs[1:] - logs[:-1], np.nan)
    count = np.isfinite(step).sum(axis=1)
    enough = count >= STRIPE_MIN_PIXELS
    jump, agreed = np.zeros(len(step), int), np.zeros(len(step), bool)
    if enough.any():
        step, count = step[enough], count[enough]
        middle = np.nanmedian(step, axis=1)
        spread = 1.4826 * np.nanmedian(np.abs(step - middle[:, None]), axis=1)
        noise = 1.2533 * spread / np.sqrt(count)  # standard error of the median
        real = np.abs(middle) > np.maximum(np.log1p(contrast), 4 * noise)
        jump[enough] = np.where(real, np.sign(middle), 0)
        # Unchanged pixels wobble both ways, so only those with half the typical change count.
        same = (step * np.sign(middle)[:, None] > np.abs(middle)[:, None] / 2).sum(axis=1)
        agreed[enough] = same >= STRIPE_AGREEMENT * count
    return jump, agreed, enough


def _striped_rows(
    values: np.ndarray, usable: np.ndarray, contrast: float, max_width: int
) -> tuple[np.ndarray, bool]:
    """Rows in bands that start with a jump and end with the opposite jump.

    A row of fields can look like a wide band, but its pixels change by different amounts and
    in different directions. So a band wider than one row also needs most pixels to agree.
    Returns a flag per row, and whether there were enough pixels to judge any row.
    """
    jump, agreed, enough = _row_jumps(values, usable, contrast)
    striped = np.zeros(len(values), bool)
    # Narrow bands first, and each jump is used once: otherwise the land between two bands
    # would count as a band too.
    for width in range(1, max_width + 1):
        for start in np.flatnonzero(jump[:-width]):
            end = start + width
            if jump[start] == -jump[end] != 0 and not jump[start + 1 : end].any():
                striped[start + 1 : end + 1] = True
                jump[start] = jump[end] = 0
        if width == 1:
            jump[~agreed] = 0
    return striped, bool((enough[1:] & enough[:-1]).any())


def _check_stripes(samples: dict, clear: np.ndarray, policy: Policy) -> tuple[Check, np.ndarray]:
    """R10. samples maps a band to (some columns of every row, some rows of every column)."""
    limits, marked = policy.r10, np.zeros(clear.shape, bool)
    skip = _stripe_steps(clear.shape)
    worst, where, judged = 0.0, "", False
    for band, by_direction in samples.items():
        for direction, values in zip(("rows", "columns"), by_direction, strict=True):
            usable = clear[:, :: skip[1]] if direction == "rows" else clear[:: skip[0]].T
            striped, enough = _striped_rows(values, usable, limits.min_contrast, limits.max_width)
            judged |= enough
            if direction == "rows":
                marked[striped] = True
            else:
                marked[:, striped] = True
            if (pct := 100 * striped.mean()) > worst:
                worst, where = pct, f"striped {direction}, worst in {band}"
    if not judged:
        return Check("R10", NOT_RUN, "too few clear pixels to look for stripes"), marked
    status = WARN if worst > limits.warn_pct else PASS
    return Check("R10", status, where or "stripes", round(worst, 4), limits.warn_pct), marked


def _stripe_steps(shape: tuple) -> tuple[int, int]:
    return tuple(max(1, side // STRIPE_SAMPLES) for side in shape)


def check_pixels(granule: Granule, policy: Policy) -> PixelResult:
    """R3 to R6 and R10 to R12. Raises RasterioError or OSError if pixels cannot be read."""
    product, r3, r4 = policy.product, policy.r3[granule.product], policy.r4
    digest = hashlib.sha256()

    def read(layer):
        with rasterio.open(granule.layers[layer]) as src:
            data = src.read(1)
            digest.update(f"{layer}|{data.dtype}|{data.shape}|{tuple(src.transform)}|".encode())
            digest.update(data)
            return data, src.nodata

    fmask = read("Fmask")[0].astype(np.uint8)
    missing = fmask == product.fmask.fill_value
    saturated = np.zeros(fmask.shape, bool)
    impossible = np.zeros(fmask.shape, bool)
    zero = np.ones(fmask.shape, bool)
    partly_zero, zeros_in = np.zeros(fmask.shape, bool), {}
    samples, skip = {}, _stripe_steps(fmask.shape)
    low, high = r4.min_reflectance / product.scale, r4.max_reflectance / product.scale
    for band in product.required_bands[granule.product]:
        data, nodata = read(band)
        missing |= data == product.fill_value
        if nodata is not None:
            missing |= data == nodata
        saturated |= data == product.saturated_value
        impossible |= (data < low) | (data > high)
        zero_here = data == 0
        zero &= zero_here
        # Dark water has scattered zeros in single bands, so only solid patches count.
        solid = without_thin_parts(zero_here)
        if solid.any():
            partly_zero |= solid
            zeros_in[band] = np.packbits(solid)  # an eighth of the memory
        samples[band] = (data[:, :: skip[1]].copy(), data[:: skip[0]].T.copy())

    zero &= ~missing
    valid = ~missing & ~zero
    partly_zero &= valid
    saturated &= valid
    cloud = any_bit(fmask, product.fmask.cloud_bits) & valid
    shadow = any_bit(fmask, product.fmask.shadow_bits) & valid
    cloudy = cloud | shadow
    clear = valid & ~cloudy & ~saturated & ~partly_zero
    impossible &= clear

    n_valid, n_clear = int(valid.sum()), int(clear.sum())
    n_impossible = int(impossible.sum())
    stripes, striped = _check_stripes(samples, clear, policy)
    n_partly_zero = int(partly_zero.sum())
    packed = np.packbits(partly_zero)
    bands = ", ".join(band for band, solid in zeros_in.items() if (solid & packed).any())
    where = f", found in {bands}" if bands else ""
    checks = [
        _share("R3", "missing pixels", int(missing.sum()), missing.size, r3),
        _share("R4", "impossible reflectance in clear pixels", n_impossible, n_clear, r4),
        _share("R5", "saturated pixels", int(saturated.sum()), n_valid, policy.r5),
        _share("R6", "cloud and cloud shadow", int(cloudy.sum()), n_valid, policy.r6),
        stripes,
        _share("R11", "zeros not marked as missing", int(zero.sum()), zero.size, policy.r11),
        _share("R12", f"zeros in some bands only{where}", n_partly_zero, zero.size, policy.r12),
    ]
    mask = np.zeros(fmask.shape, np.uint8)
    reasons = (missing, impossible, saturated, cloud, shadow, zero | partly_zero, striped & clear)
    for bit, reason in enumerate(reasons):  # in the order of MASK_BITS; R9 adds the last one
        mask |= reason.astype(np.uint8) << bit
    score = round(100 * (n_clear - n_impossible) / mask.size, 1)
    clear &= ~impossible
    other = (*product.fmask.snow_bits, *product.fmask.water_bits)
    some = (slice(None, None, skip[0]), slice(None, None, skip[1]))
    land = clear[some] & ~any_bit(fmask[some], other)
    colours = {band: by_row[:: skip[0]] for band, (by_row, _) in samples.items()}
    return PixelResult(checks, mask, clear, score, digest.hexdigest(), colours, land, samples)


def check_duplicates(tiles: list[tuple[str, str | None]]) -> list[Check]:
    """R7, over the whole batch. Each tile is (granule ID, content hash or None)."""
    by_id, by_content = defaultdict(list), defaultdict(list)
    for index, (granule_id, content) in enumerate(tiles):
        if content is not None:
            by_id[granule_id].append(index)
            by_content[content].append(index)
    checks = []
    for index, (granule_id, content) in enumerate(tiles):
        if content is None:
            checks.append(Check("R7", NOT_RUN, "pixels were not read"))
        elif any(tiles[other][1] != content for other in by_id[granule_id]):
            checks.append(Check("R7", FAIL, "same ID as another tile with different content"))
        elif twins := [tiles[other][0] for other in by_content[content] if other != index]:
            checks.append(Check("R7", WARN, f"same content as {', '.join(twins)}"))
        else:
            checks.append(Check("R7", PASS, "no duplicate in this batch"))
    return checks


def decide(checks: list[Check], required_rules: tuple[str, ...]) -> str:
    """The most severe result wins; a required rule that did not run is at least WARN."""
    status = max((c.status for c in checks if c.status != NOT_RUN), key=SEVERITY.get, default=WARN)
    skipped = any(c.status == NOT_RUN and c.rule in required_rules for c in checks)
    return WARN if status == PASS and skipped else status
