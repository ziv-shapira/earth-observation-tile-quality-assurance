"""Rule R13: do the bands look like the colours their names promise?

Land reflects each colour in a known order. Blue is darker than green, for example, and near
infrared is brighter than red. If most pixels break that order, two files may be swapped.
"""

from itertools import combinations

import numpy as np

from imageqa.checks import NOT_RUN, PASS, WARN, Check

# Positions in the product's list of required bands.
BLUE, GREEN, RED, NEAR, SHORT, SHORT_2 = range(6)

# (darker, brighter) on nearly all land.
ALWAYS = ((BLUE, GREEN), (GREEN, NEAR), (RED, NEAR), (GREEN, SHORT), (RED, SHORT), (SHORT_2, SHORT))
# (darker, brighter) on dense plants. On bare ground it is the other way round.
PLANTS = ((RED, GREEN), (SHORT, NEAR))

UNLIKELY = "of clear land has its bands in an unlikely order"
MIN_PIXELS = 100
MIN_SHARE = 0.01  # of the sampled pixels; fewer than this say nothing about a tile


def _worst(values: np.ndarray, needed: float) -> float | None:
    """Largest share of pixels, over all comparisons, that break the expected order."""
    if values.shape[1] < needed:
        return None
    shares = [np.mean(values[dark] > values[bright]) for dark, bright in ALWAYS]
    # Both groups are found without relying on which of green and red, or of near infrared and
    # the first shortwave band, is which: those are the pairs in question.
    strongest = np.maximum(values[NEAR], values[SHORT])
    visible = np.maximum(values[GREEN], values[RED])
    plants = (strongest > 3 * visible) & (strongest > 2.5 * values[SHORT_2])
    bare = (strongest < 2.5 * visible) & (strongest < 1.7 * values[SHORT_2])
    judged = plants.sum() + bare.sum()
    if judged >= needed:
        for dark, bright in PLANTS:
            wrong = (values[dark] > values[bright]) & plants
            wrong |= (values[dark] < values[bright]) & bare
            shares.append(wrong.sum() / judged)
    return float(max(shares))


def check_band_order(samples: dict, land: np.ndarray, warn_pct: float) -> Check:
    """R13. samples maps the six bands, in order, to pixels; land marks the clear land in them."""
    names = list(samples)
    if len(names) != 6:
        return Check("R13", NOT_RUN, "needs the six standard bands")
    values = np.stack([samples[name][land] for name in names]).astype(np.float32)
    values = values[:, (values > 0).all(axis=0)]
    needed = max(MIN_PIXELS, MIN_SHARE * land.size)
    worst = _worst(values, needed)
    if worst is None:
        return Check("R13", NOT_RUN, "too little clear land to compare the bands")
    pct = round(100 * worst, 4)
    if pct <= warn_pct:
        return Check("R13", PASS, UNLIKELY, pct, warn_pct)

    def exchanged(pair):
        order = list(range(6))
        order[pair[0]], order[pair[1]] = pair[1], pair[0]
        return _worst(values[order], needed)

    # Similar bands can make several swaps fit equally well, so name them all, the best fit first.
    fits = sorted((exchanged(pair), pair) for pair in combinations(range(6), 2))
    likely = [f"{names[a]} and {names[b]}" for left, (a, b) in fits if 100 * left <= warn_pct / 2]
    detail = UNLIKELY
    if likely:
        detail += f"; possible swap: {', or '.join(likely)}"
    return Check("R13", WARN, detail, pct, warn_pct)
