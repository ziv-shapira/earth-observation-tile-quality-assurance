"""Rules R1 to R7. Each returns a Check; none of them writes files."""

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

MASK_BITS = {"missing": 0, "impossible_value": 1, "saturated": 2, "cloud": 3, "cloud_shadow": 4}


@dataclass(frozen=True)
class Check:
    rule: str
    status: str
    detail: str
    measured_pct: float | None = None
    warn_pct: float | None = None
    fail_pct: float | None = None


@dataclass
class PixelResult:
    checks: list[Check]
    mask: np.ndarray
    score: float
    content_sha256: str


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


def _any_bit(values: np.ndarray, bits: tuple[int, ...]) -> np.ndarray:
    return (values & np.uint8(sum(1 << bit for bit in set(bits)))) != 0


def _share(rule: str, what: str, bad: int, total: int, limits: Limits) -> Check:
    if total == 0:
        return Check(rule, NOT_RUN, f"no pixels to check for {what}")
    pct = 100 * bad / total
    status = FAIL if pct > limits.fail_pct else WARN if pct > limits.warn_pct else PASS
    return Check(rule, status, what, round(pct, 4), limits.warn_pct, limits.fail_pct)


def check_pixels(granule: Granule, policy: Policy) -> PixelResult:
    """R3 to R6. Raises RasterioError or OSError if pixels cannot be read."""
    product, r4 = policy.product, policy.r4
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
    low, high = r4.min_reflectance / product.scale, r4.max_reflectance / product.scale
    for band in product.required_bands[granule.product]:
        data, nodata = read(band)
        missing |= data == product.fill_value
        if nodata is not None:
            missing |= data == nodata
        saturated |= data == product.saturated_value
        impossible |= (data < low) | (data > high)

    valid = ~missing
    saturated &= valid
    cloud = _any_bit(fmask, product.fmask.cloud_bits) & valid
    shadow = _any_bit(fmask, product.fmask.shadow_bits) & valid
    cloudy = cloud | shadow
    clear = valid & ~cloudy & ~saturated
    impossible &= clear

    n_valid, n_clear = int(valid.sum()), int(clear.sum())
    n_impossible = int(impossible.sum())
    checks = [
        _share("R3", "missing pixels", int(missing.sum()), missing.size, policy.r3),
        _share("R4", "impossible reflectance in clear pixels", n_impossible, n_clear, r4),
        _share("R5", "saturated pixels", int(saturated.sum()), n_valid, policy.r5),
        _share("R6", "cloud and cloud shadow", int(cloudy.sum()), n_valid, policy.r6),
    ]
    mask = np.zeros(fmask.shape, np.uint8)
    layers = dict(zip(MASK_BITS, (missing, impossible, saturated, cloud, shadow), strict=True))
    for name, bit in MASK_BITS.items():
        mask |= layers[name].astype(np.uint8) << bit
    score = round(100 * (n_clear - n_impossible) / mask.size, 1)
    return PixelResult(checks, mask, score, digest.hexdigest())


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
