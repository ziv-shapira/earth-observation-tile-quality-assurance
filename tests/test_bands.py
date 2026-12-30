from itertools import combinations

import numpy as np
import pytest

from eoqa.bands import check_band_order
from eoqa.batch import run_batch
from eoqa.policy import DEFAULT_POLICY, load_policy
from eoqa.rules import NOT_RUN, PASS, WARN
from eoqa.synth import BANDS, L30_BANDS, granule_id, write_granule

# Reflectance x 10000 of typical ground: blue, green, red, near infrared, two shortwave bands.
SOIL = (900, 1300, 1800, 2600, 3400, 2900)
CROP = (300, 700, 400, 4500, 2000, 900)


def ground(*kinds, bands=BANDS):
    """100 x 100 pixels, split into equal strips of each kind of ground, with some noise."""
    rng = np.random.default_rng(0)
    strips = [np.tile(np.array(kind)[:, None], 10_000 // len(kinds)) for kind in kinds]
    pixels = np.concatenate(strips, axis=1) * rng.normal(1, 0.03, (6, 10_000))
    return {b: v.reshape(100, 100).astype(np.int16) for b, v in zip(bands, pixels, strict=True)}


def judge(samples, land=None):
    return check_band_order(samples, np.ones((100, 100), bool) if land is None else land, 50.0)


@pytest.mark.parametrize("bands", [BANDS, L30_BANDS])
@pytest.mark.parametrize("kinds", [(SOIL,), (CROP,), (SOIL, CROP)])
def test_normal_land_passes(kinds, bands):
    assert judge(ground(*kinds, bands=bands)).status == PASS


@pytest.mark.parametrize("pair", [p for p in combinations(BANDS, 2) if p != ("B8A", "B12")])
def test_swaps_are_caught_and_named(pair):
    samples = ground(SOIL, SOIL, SOIL, CROP)
    samples[pair[0]], samples[pair[1]] = samples[pair[1]], samples[pair[0]]
    check = judge(samples)
    assert check.status == WARN
    assert check.detail.endswith(f"possible swap: {pair[0]} and {pair[1]}")


def test_every_swap_that_fits_is_named():
    samples = ground(CROP)  # over crops, green and the second shortwave band look alike
    samples["B02"], samples["B03"] = samples["B03"], samples["B02"]
    named = judge(samples).detail.partition("possible swap: ")[2].split(", or ")
    assert {"B02 and B03", "B03 and B12"} <= set(named)


def test_a_disorder_no_swap_explains_names_no_bands():
    samples = ground(SOIL)
    turned = dict(zip(BANDS, reversed(samples.values()), strict=True))
    check = judge(turned)
    assert check.status == WARN
    assert "possible swap" not in check.detail


def test_needs_land_and_all_six_bands():
    samples = ground(SOIL)
    few = np.zeros((100, 100), bool)
    few[0, :99] = True
    assert judge(samples, few).status == NOT_RUN
    samples.pop("B12")
    assert judge(samples).status == NOT_RUN


@pytest.mark.parametrize(("bit", "status"), [(0, WARN), (4, NOT_RUN), (5, NOT_RUN)])
def test_whole_tile_with_swapped_files(tmp_path, bit, status):
    def swap(layers):  # bit 4 is snow and bit 5 is water, which this rule leaves out
        layers["B03"], layers["B04"] = layers["B04"], layers["B03"]
        layers["Fmask"][:] = 1 << bit

    write_granule(tmp_path / "in", granule_id(), edit=swap)
    result = run_batch(tmp_path / "in", tmp_path / "out", load_policy(DEFAULT_POLICY))
    tile = result["features"][0]["properties"]
    assert (tile["status"], tile["reasons"]) == ((WARN, ["R13"]) if status == WARN else (PASS, []))
