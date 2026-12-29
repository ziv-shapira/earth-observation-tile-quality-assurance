import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from eoqa.batch import run_batch
from eoqa.policy import DEFAULT_POLICY as POLICY
from eoqa.policy import load_policy
from eoqa.rules import FAIL, NOT_RUN, PASS, WARN
from eoqa.synth import BANDS, UTM_36N_WITHOUT_EPSG, _scene, _write_layers

DAYS = ("2023100", "2024200", "2026050")  # any time of year will do


def moved(data, rows, columns):
    """Move an image by a fraction of a pixel, by mixing neighbouring pixels."""
    for axis, distance in ((0, rows), (1, columns)):
        whole = int(np.floor(distance))
        part = distance - whole
        near, far = np.roll(data, whole, axis), np.roll(data, whole + 1, axis)
        data = (1 - part) * near + part * far
    return np.round(data).astype(np.int16)


def write(folder, day, *, rows=0, columns=0, bands=BANDS, cloud=0.0, other_land=False,
    tile="36RXV",
):  # fmt: skip
    layers = _scene(1, 800, BANDS, cloud, 0)
    noise = np.random.default_rng(int(day))
    if other_land:  # fields with irregular borders, unlike the regular ones in _scene
        row, column = (np.repeat(np.arange(200), noise.integers(4, 25, 200))[:800] for _ in "rc")
        for band in BANDS:
            layers[band] = noise.integers(500, 4000, (200, 200), np.int16)[row][:, column]
    for band in BANDS:
        if band in bands:
            layers[band] = moved(layers[band].astype(np.float32), rows, columns)
        layers[band] = layers[band] + noise.integers(-40, 41, layers[band].shape, np.int16)
    gid = f"HLS.S30.T{tile}.{day}T082000.v2.0"
    _write_layers(folder, gid, layers, BANDS, UTM_36N_WITHOUT_EPSG)
    return gid


def check(tmp_path, *, earlier=DAYS, **tile):
    for day in earlier:
        write(tmp_path / "earlier", day)
    gid = write(tmp_path / "in", "2026100", **tile)
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY), tmp_path / "earlier")
    record = json.loads((tmp_path / "out" / "records" / f"{gid}.json").read_text("utf-8"))
    return record, next(c for c in record["checks"] if c["rule"] == "R8")


@pytest.mark.parametrize(
    ("rows", "columns", "status"),
    [(0, 0, PASS), (0.3, 0, PASS), (0, -0.75, WARN), (-1, 1, FAIL), (20, -7, FAIL)],
)
def test_measures_the_shift(tmp_path, rows, columns, status):
    record, r8 = check(tmp_path, rows=rows, columns=columns)
    assert r8["measured_px"] == pytest.approx(np.hypot(rows, columns), abs=0.12)
    assert record["status"] == r8["status"] == status
    assert len(record["provenance"]["baseline"]) == 3


def test_one_shifted_band_is_named(tmp_path):
    _, r8 = check(tmp_path, columns=2, bands=("B8A",))
    assert r8["status"] == FAIL
    assert "near infrared" in r8["detail"]


def test_wrong_coordinates_count_as_a_shift(tmp_path):
    for day in DAYS:
        write(tmp_path / "earlier", day)
    gid = write(tmp_path / "in", "2026100")
    for path in (tmp_path / "in").glob("*.tif"):
        with rasterio.open(path, "r+") as dst:
            dst.transform = from_origin(600060, 3500040, 30, 30)  # 60 m east of the others
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY), tmp_path / "earlier")
    record = json.loads((tmp_path / "out" / "records" / f"{gid}.json").read_text("utf-8"))
    r8 = next(c for c in record["checks"] if c["rule"] == "R8")
    assert (r8["status"], round(r8["measured_px"])) == (FAIL, 2)


def test_other_land_does_not_line_up(tmp_path):
    record, r8 = check(tmp_path, other_land=True)
    assert r8["status"] == WARN
    assert "does not line up" in r8["detail"]


def test_one_shifted_earlier_tile_does_not_decide(tmp_path):
    write(tmp_path / "earlier", "2025100", rows=5)
    assert check(tmp_path)[1]["status"] == PASS


@pytest.mark.parametrize(
    "tile",
    [{"earlier": DAYS[:2]}, {"earlier": (*DAYS[:2], "2026200")}, {"cloud": 0.7}, {"tile": "36RXU"}],
)
def test_not_enough_to_compare(tmp_path, tile):
    assert check(tmp_path, **tile)[1]["status"] == NOT_RUN
