"""Rule R14: is one long strip of the tile darker or brighter than the land on both sides?

A faulty strip has two straight, parallel edges that cross the whole tile. Brightness jumps the
same way all along the first and jumps back all along the second. Land rarely does that. The
strip may be tilted, as a satellite's path is.
"""

import math

import numpy as np

from imageqa.checks import NOT_RUN, PASS, WARN, Check

MAX_TILT = math.tan(math.radians(15))  # from the tile's rows or columns
MAX_STRIP = 256  # pixels from one edge to the other
GAP = 2  # pixels on each side of an edge that are compared; allows for a slightly rough edge
FULL_JUMP = 0.05  # change in log brightness that counts as full agreement
MIN_COVER = 0.5  # share of a line that must be clear land


def _slide(values: np.ndarray, by: int) -> np.ndarray:
    """Move values by some positions along the last axis, filling up with zeros."""
    moved = np.zeros_like(values)
    if by > 0:
        moved[..., :-by] = values[..., by:]
    elif by < 0:
        moved[..., -by:] = values[..., :by]
    else:
        moved[:] = values
    return moved


def _line_sums(values: np.ndarray) -> np.ndarray:
    """Sums along slanted lines: result[drift, start], for drifts up to one position a step.

    values is (steps, positions), with a power of two as the number of steps. Short lines are
    joined into lines twice as long until they cross the whole tile (Brady's fast transform).
    """
    lines = values[:, None, :]
    while len(lines) > 1:
        first, second = lines[::2], lines[1::2]
        length = lines.shape[1]
        joined = np.empty((len(first), 2 * length, lines.shape[2]), np.float32)
        for drift in range(length):
            joined[:, 2 * drift] = first[:, drift] + _slide(second[:, drift], drift)
            joined[:, 2 * drift + 1] = first[:, drift] + _slide(second[:, drift], drift + 1)
        lines = joined
    return lines[0]


def _highest_ahead(values: np.ndarray) -> np.ndarray:
    """The highest value within the next MAX_STRIP positions."""
    highest, reach = _slide(values, 1), 1
    while reach < MAX_STRIP:
        highest = np.maximum(highest, _slide(highest, reach))
        reach *= 2
    return highest


def _find_strip(bands: dict, clear: np.ndarray, step: int) -> tuple | None:
    """The best strip that runs along the second axis of (positions, samples) arrays.

    step is the distance between samples in pixels. Returns (agreement, band, first edge at
    sample 0, drift per sample, width), or None if no line has enough clear land.
    """
    positions, samples = clear.shape
    steps = 2 ** round(math.log2(samples))
    used = min(steps, samples)
    steepest = MAX_TILT * step
    pad = math.ceil(steepest * steps) + 1  # room for lines that enter through the side
    inside = slice(pad + GAP, pad + positions - GAP)
    clear = clear[:, :used].T
    both = clear[:, 2 * GAP :] & clear[:, : -2 * GAP]
    cover = np.zeros((steps, positions + 2 * pad), np.float32)
    cover[:used, inside] = both
    jumps = {}
    for band, values in bands.items():
        usable = clear & (values[:, :used].T > 0)
        logs = np.log(np.where(usable, values[:, :used].T, 1).astype(np.float32))
        jump = np.clip((logs[:, 2 * GAP :] - logs[:, : -2 * GAP]) / FULL_JUMP, -1, 1)
        usable = usable[:, 2 * GAP :] & usable[:, : -2 * GAP]
        jumps[band] = np.zeros_like(cover)
        jumps[band][:used, inside] = np.where(usable, jump, 0)

    def lines(values, lean):
        return _line_sums(np.stack([_slide(row, lean * i) for i, row in enumerate(values)]))

    best = None
    for lean in range(math.floor(-steepest), math.ceil(steepest)):
        drifts = lean + np.arange(steps) / max(1, steps - 1)
        allowed = np.abs(drifts) <= steepest
        count = lines(cover, lean)[allowed]
        enough = count >= MIN_COVER * steps
        if not enough.any():
            continue
        best = best or (0.0, "", 0, 0.0, 0)
        for band, jump in jumps.items():
            mean = np.where(enough, lines(jump, lean)[allowed] / np.maximum(count, 1), 0)
            hopeful = np.minimum(mean.max(axis=1), -mean.min(axis=1)) > best[0]
            if not hopeful.any():
                continue
            mean = mean[hopeful]
            darker = np.minimum(-mean, _highest_ahead(mean))
            brighter = np.minimum(mean, _highest_ahead(-mean))
            paired = np.maximum(darker, brighter)
            line, start = np.unravel_index(paired.argmax(), paired.shape)
            agreement = float(paired[line, start])
            if agreement > best[0]:
                sign = 1 if darker[line, start] >= brighter[line, start] else -1
                ahead = sign * mean[line, start + 1 : start + 1 + MAX_STRIP]
                width = int(ahead.argmax()) + 1
                drift = float(drifts[allowed][hopeful][line])
                best = (agreement, band, int(start) - pad, drift, width)
    return best


def check_strips(samples: dict, clear: np.ndarray, warn_pct: float) -> tuple[Check, np.ndarray]:
    """R14. samples maps a band to (some columns of every row, some rows of every column).

    Returns the check and the pixels of the strip, if there is one.
    """
    marked = np.zeros(clear.shape, bool)
    found = []
    for axis, direction in enumerate(("left to right", "top to bottom")):
        bands = {band: pair[axis] for band, pair in samples.items()}
        across = clear if axis == 0 else clear.T
        count = next(iter(bands.values())).shape[1]
        step = max(1, math.ceil(across.shape[1] / count))
        if count < 2 or across.shape[0] <= 2 * GAP:
            continue
        if strip := _find_strip(bands, across[:, ::step], step):
            found.append((*strip, direction, step))
    if not found:
        return Check("R14", NOT_RUN, "too little clear land to look for single strips"), marked
    agreement, band, first, drift, width, direction, step = max(found)
    pct = round(100 * agreement, 4)
    if pct <= warn_pct:
        return Check("R14", PASS, "agreement along the edges of a strip", pct, warn_pct), marked
    across = marked if direction == "left to right" else marked.T
    edge = first + drift * np.arange(across.shape[1]) / step
    place = np.arange(across.shape[0])[:, None]
    across[(place >= edge) & (place < edge + width)] = True
    detail = (
        f"agreement along the edges of a strip about {width} pixels wide in {band}, {direction}"
    )
    return Check("R14", WARN, detail, pct, warn_pct), marked
