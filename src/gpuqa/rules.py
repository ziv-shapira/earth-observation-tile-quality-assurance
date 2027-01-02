"""Rules G1 and G2. G1 reads the image, G2 compares it with a correct one.

Different card models draw the same scene slightly differently, so a correct image from another
model says nothing about a fault. Without one from the same model, G2 does not run.
"""

from dataclasses import dataclass

import numpy as np
from rasterio.errors import RasterioError

from imageqa.checks import FAIL, NOT_RUN, PASS, WARN, Check

from .images import Image, read_rgb
from .policy import Policy

UNREADABLE = (RasterioError, OSError, ValueError)
MASK_BITS = {"different": 0}


@dataclass
class Result:
    checks: list[Check]
    mask: np.ndarray | None = None  # changed pixels
    reference: Image | None = None


def _compare(pixels: np.ndarray, image: Image, references: list[Image], policy: Policy) -> Result:
    same = [r for r in references if r.driver == image.driver]
    if not references:
        detail = f"no correct image of this scene for the model {image.model}"
        return Result([Check("G2", NOT_RUN, detail)])
    limits = policy.same_driver if same else policy.other_driver
    best, other_size = None, None
    for reference in same or references:
        try:
            correct = read_rgb(reference.path)
        except UNREADABLE:
            continue
        if correct.shape != pixels.shape:
            other_size = (reference, correct.shape)
            continue
        change = np.abs(pixels.astype(np.int16) - correct).max(axis=0)
        mask = change > limits.min_change
        # Several other drivers may have a correct image. The closest one explains most.
        if best is None or mask.mean() < best[0]:
            best = (mask.mean(), mask, reference)
    if best is None and other_size is None:
        return Result([Check("G2", NOT_RUN, "the correct image cannot be read")])
    if best is None:
        reference, (_, height, width) = other_size
        detail = (
            f"the image is {pixels.shape[2]} x {pixels.shape[1]} pixels, "
            f"but the correct one is {width} x {height}"
        )
        return Result([Check("G2", WARN, detail)], reference=reference)
    share, mask, reference = best
    source = "the same driver" if same else f"another driver ({reference.driver})"
    detail = f"pixels changed by more than {limits.min_change} levels, compared with {source}"
    status = WARN if 100 * share > limits.warn_pct else PASS
    check = Check("G2", status, detail, round(float(100 * share), 4), limits.warn_pct)
    return Result([check], mask, reference)


def check_image(image: Image, references: list[Image], policy: Policy) -> Result:
    """references are the correct images of the same scene from the same card model."""
    try:
        pixels = read_rgb(image.path)
    except UNREADABLE as exc:
        stopped = Check("G2", NOT_RUN, "stopped by G1")
        return Result([Check("G1", FAIL, f"cannot read the image: {exc}"), stopped])
    result = _compare(pixels, image, references, policy)
    result.checks.insert(0, Check("G1", PASS, "complete PNG file"))
    return result
