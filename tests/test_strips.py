import json

import numpy as np
import pytest
import rasterio

from eoqa.batch import run_batch
from eoqa.policy import DEFAULT_POLICY, load_policy
from eoqa.rules import MASK_BITS, NOT_RUN, PASS, WARN
from eoqa.strips import check_strips
from eoqa.synth import granule_id, write_granule

SIZE = 300


def strip(width, tilt=0.0, middle=0.4):
    """A strip from top to bottom. tilt is in columns per row."""
    rows, columns = np.arange(SIZE)[:, None], np.arange(SIZE)[None, :]
    left = np.round(middle * SIZE + tilt * (rows - SIZE / 2) - width / 2)
    return (columns >= left) & (columns < left + width)


def judge(damage=None, factor=0.8, clear=None, every=1):
    """Check land with uneven brightness, with some of it made darker or brighter."""
    rng = np.random.default_rng(0)
    bands = {b: 2000 * np.exp(rng.normal(0, 0.05, (SIZE, SIZE))) for b in ("B03", "B04")}
    if damage is not None:
        bands["B04"][damage] *= factor
    samples = {b: (v[:, ::every], v[::every].T) for b, v in bands.items()}
    return check_strips(samples, np.ones((SIZE, SIZE), bool) if clear is None else clear, 60.0)


@pytest.mark.parametrize("width", [2, 5, 20, 100])
@pytest.mark.parametrize("tilt", [0, 0.18, -0.18])
@pytest.mark.parametrize("factor", [0.8, 1.25])
def test_one_strip_is_found_and_marked(width, tilt, factor):
    damage = strip(width, tilt)
    check, marked = judge(damage, factor)
    assert check.status == WARN
    assert "in B04, top to bottom" in check.detail
    assert int(check.detail.split("about ")[1].split()[0]) == pytest.approx(width, abs=4)
    near = np.zeros_like(damage)  # the edges may be a few pixels off
    for by in range(-4, 5):
        near |= np.roll(damage, by, axis=1)
    assert not (marked & ~near).any()
    assert marked.any()


def test_strip_from_left_to_right_and_sparse_samples():
    check, marked = judge(strip(20, 0.18).T, every=3)
    assert check.status == WARN
    assert "left to right" in check.detail
    assert (marked & strip(20, 0.18).T).sum() > 0.8 * strip(20).sum()


def test_ordinary_edges_are_not_strips():
    one_edge = np.zeros((SIZE, SIZE), bool)
    one_edge[:, 150:] = True  # a coast, for example
    short = strip(20) & (np.arange(SIZE)[:, None] < SIZE // 3)
    too_wide = strip(290, middle=0.5)
    for damage in (None, one_edge, short, too_wide):
        check, marked = judge(damage)
        assert check.status == PASS
        assert not marked.any()


def test_cloud_cannot_be_judged():
    clear = np.zeros((SIZE, SIZE), bool)
    clear[:100, :100] = True
    assert judge(strip(20), clear=clear)[0].status == NOT_RUN


def test_whole_tile(tmp_path):
    def edit(layers):
        for band in ("B02", "B03", "B04", "B8A", "B11", "B12"):
            layers[band][:] = layers[band] // 20 + 1000 * (1 + ("B8A", "B11").count(band))
        layers["B04"][:, 40:60] = layers["B04"][:, 40:60] * 0.7

    gid = granule_id()
    write_granule(tmp_path / "in", gid, edit=edit)
    result = run_batch(tmp_path / "in", tmp_path / "out", load_policy(DEFAULT_POLICY))
    assert "R14" in result["features"][0]["properties"]["reasons"]
    record = json.loads((tmp_path / "out" / "records" / f"{gid}.json").read_text("utf-8"))
    assert record["status"] == WARN
    with rasterio.open(tmp_path / "out" / "masks" / f"{gid}_reasons.tif") as src:
        stripe = src.read(1) >> MASK_BITS["stripe"] & 1
    assert stripe[:, 44:56].all()
    assert not stripe[:, :36].any()
