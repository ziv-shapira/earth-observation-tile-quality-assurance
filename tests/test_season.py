import json

import numpy as np
import pytest
import rasterio

from eoqa.batch import BatchError, run_batch
from eoqa.policy import DEFAULT_POLICY as POLICY
from eoqa.policy import load_policy
from eoqa.rules import NOT_RUN, PASS, WARN
from eoqa.synth import BANDS, L30_BANDS, write_granule

EARLIER = ("2023100", "2024105", "2025095")
BARE, GREEN = (2000, 2500), (500, 4000)  # red, near infrared


def write(folder, day, *, tile="36RXV", product="S30", land=GREEN, edit=None, whole=False):
    """A flat 100 x 100 tile of one kind of land. day is the year and the day of the year."""
    bands, near = (BANDS, "B8A") if product == "S30" else (L30_BANDS, "B05")

    def paint(layers):
        for position, value in ((0, 300), (1, 700), (4, 2000), (5, 900)):  # as over crops
            layers[bands[position]][:] = value
        layers["B04"][:], layers[near][:] = land
        if edit:
            edit(layers)

    gid = f"HLS.{product}.T{tile}.{day}T082000.v2.0"
    needed = ("B04", near, "Fmask")  # all that a baseline tile has to have
    skip = () if whole else {*bands, "SZA", "SAA", "VZA", "VAA"} - {*needed}
    write_granule(folder, gid, seed=int(day), bands=bands, edit=paint, skip=skip)
    return gid


def check(tmp_path, *, day="2026100", earlier=EARLIER, land=GREEN, edit=None, **baseline):
    """Check one tile. baseline describes the earlier tiles, which are green by default."""
    for number, when in enumerate(earlier):
        write(tmp_path / "earlier" / str(number), when, **baseline)
    gid = write(tmp_path / "in", day, land=land, edit=edit, whole=True)
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY), tmp_path / "earlier")
    record = json.loads((tmp_path / "out" / "records" / f"{gid}.json").read_text("utf-8"))
    return record, next(c for c in record["checks"] if c["rule"] == "R9")


def changed(count):
    def edit(layers):
        layers["B04"].reshape(-1)[:count], layers["B8A"].reshape(-1)[:count] = BARE

    return edit


@pytest.mark.parametrize(("count", "status"), [(0, PASS), (1000, PASS), (1009, WARN)])
def test_limit(tmp_path, count, status):
    def edit(layers):
        changed(min(count, 1000))(layers)
        if count > 1000:  # one more patch of 3 x 3 pixels
            layers["B04"][50:53, 50:53], layers["B8A"][50:53, 50:53] = BARE

    record, r9 = check(tmp_path, edit=edit)
    assert record["status"] == r9["status"] == status
    assert r9["measured_pct"] == count / 100


def test_never_fails_and_does_not_lower_the_score(tmp_path):
    record, r9 = check(tmp_path, land=BARE)
    assert (record["status"], record["reasons"], record["score"]) == (WARN, ["R9"], 100.0)
    assert "fail_pct" not in r9
    used = record["provenance"]["baseline"]
    assert len(used) == 3 and all(len(t["inputs"]["B04"]["sha256"]) == 64 for t in used)


def test_landsat_can_be_the_baseline_for_sentinel(tmp_path):
    assert check(tmp_path, product="L30")[1]["status"] == PASS


@pytest.mark.parametrize(
    "earlier",
    [
        ("2024100", "2025100"),  # too few years
        ("2025095", "2025100", "2025105"),  # three tiles, one year
        ("2023100", "2024100", "2025121"),  # one is 21 days off
        ("2023100", "2024100", "2026095"),  # one is from the same year
        ("2024100", "2025100", "2027100"),  # one is from a later year
    ],
)
def test_not_enough_years(tmp_path, earlier):
    record, r9 = check(tmp_path, earlier=earlier, land=BARE)
    assert (record["status"], r9["status"]) == (PASS, NOT_RUN)


@pytest.mark.parametrize(("width", "flagged"), [(1, 0), (2, 0), (3, 30)])
def test_thin_lines_are_not_flagged(tmp_path, width, flagged):
    def edit(layers):
        lines = np.arange(100) % 10 < width
        layers["B04"][:, lines], layers["B8A"][:, lines] = BARE

    assert check(tmp_path, edit=edit)[1]["measured_pct"] == flagged


def test_desert_is_not_judged(tmp_path):
    for number, when in enumerate(EARLIER):
        write(tmp_path / "earlier" / str(number), when, land=BARE)
    gid = write(tmp_path / "in", "2026100", land=BARE, whole=True)
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY), tmp_path / "earlier")
    record = json.loads((tmp_path / "out" / "records" / f"{gid}.json").read_text("utf-8"))
    r9 = next(c for c in record["checks"] if c["rule"] == "R9")
    assert (record["status"], r9["status"]) == (PASS, NOT_RUN)


def test_bare_land_does_not_dilute_the_result(tmp_path):
    def half_bare(layers):
        layers["B04"][50:], layers["B8A"][50:] = BARE

    def edit(layers):
        half_bare(layers)
        changed(600)(layers)

    for number, when in enumerate(EARLIER):
        write(tmp_path / "earlier" / str(number), when, edit=half_bare)
    record, r9 = check(tmp_path, earlier=(), edit=edit)
    assert (record["status"], r9["measured_pct"]) == (WARN, 12.0)  # 600 of 5,000, not of 10,000


def test_season_can_cross_new_year(tmp_path):
    record, r9 = check(tmp_path, day="2026003", earlier=("2022360", "2023362", "2025001"))
    assert r9["status"] == PASS


def test_other_places_are_not_compared(tmp_path):
    assert check(tmp_path, tile="36RXU")[1]["status"] == NOT_RUN


def test_clouds_in_the_baseline_are_ignored(tmp_path):
    def cloudy(layers):
        layers["Fmask"][:60] = 1 << 1

    _, r9 = check(tmp_path, edit=changed(5000))
    assert r9["measured_pct"] == 50
    for number, when in enumerate(EARLIER):
        write(tmp_path / "cloudy" / str(number), when, edit=cloudy)
    run_batch(tmp_path / "in", tmp_path / "out2", load_policy(POLICY), tmp_path / "cloudy")
    record = json.loads(next((tmp_path / "out2" / "records").iterdir()).read_text("utf-8"))
    r9 = next(c for c in record["checks"] if c["rule"] == "R9")
    assert r9["status"] == NOT_RUN
    assert r9["detail"].startswith("only 40% of the clear land")


def test_water_is_not_judged(tmp_path):
    def edit(layers):
        changed(5000)(layers)
        layers["Fmask"].reshape(-1)[:5000] = 1 << 5

    assert check(tmp_path, edit=edit)[1]["measured_pct"] == 0


def test_an_unreadable_earlier_tile_is_skipped(tmp_path):
    def damage(folder):
        path = next(folder.glob("*.B04.tif"))
        path.write_bytes(path.read_bytes()[:200])

    for number, when in enumerate(("2022100", *EARLIER)):
        write(tmp_path / "earlier" / str(number), when)
    damage(tmp_path / "earlier" / "0")
    write(tmp_path / "in", "2026100", whole=True)
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY), tmp_path / "earlier")
    record = json.loads(next((tmp_path / "out" / "records").iterdir()).read_text("utf-8"))
    assert len(record["provenance"]["baseline"]) == 3
    assert next(c for c in record["checks"] if c["rule"] == "R9")["status"] == PASS


def test_empty_baseline_folder_is_refused(tmp_path):
    write(tmp_path / "in", "2026100", whole=True)
    (tmp_path / "none").mkdir()
    for folder in ("none", "absent"):
        with pytest.raises(BatchError):
            run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY), tmp_path / folder)


def test_season_shows_in_the_mask(tmp_path):
    record, _ = check(tmp_path, edit=changed(2000))
    with rasterio.open(tmp_path / "out" / record["mask"]) as src:
        assert np.count_nonzero(src.read(1) == 1 << record["mask_bits"]["season"]) == 2000
