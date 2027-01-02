import hashlib
import json

import numpy as np
import pytest
import rasterio
from rasterio.crs import CRS

from eoqa.batch import BatchError, run_batch
from eoqa.cli import main
from eoqa.granule import utm_zone
from eoqa.policy import DEFAULT_POLICY as POLICY
from eoqa.policy import PolicyError, load_policy
from eoqa.synth import (
    BANDS,
    L30_BANDS,
    granule_id,
    write_granule,
    write_sample_batch,
    write_simulated_tiles,
)
from imageqa.checks import FAIL, NOT_RUN, PASS, WARN, Check, decide

GID = granule_id()


def check(tmp_path, **granule):
    """Run one granule and return (record, {rule: check})."""
    write_granule(tmp_path / "in", GID, **granule)
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY))
    record = json.loads((tmp_path / "out" / "records" / f"{GID}.json").read_text("utf-8"))
    return record, {c["rule"]: c for c in record["checks"]}


def setter(layer, count, value):
    """Set the first count pixels of one or more layers in a 100 x 100 tile."""

    def edit(layers):
        for name in [layer] if isinstance(layer, str) else layer:
            layers[name].reshape(-1)[:count] = value

    return edit


def test_clean_tile_passes_with_full_provenance(tmp_path):
    record, checks = check(tmp_path)
    assert (record["status"], record["score"], record["reasons"]) == (PASS, 100.0, [])
    assert {c["status"] for r, c in checks.items() if r not in ("R8", "R9")} == {PASS}
    assert checks["R8"]["status"] == checks["R9"]["status"] == NOT_RUN
    provenance = record["provenance"]
    source = tmp_path / "in" / provenance["inputs"]["B04"]["file"]
    assert provenance["inputs"]["B04"]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    mask = tmp_path / "out" / record["mask"]
    assert provenance["mask_sha256"] == hashlib.sha256(mask.read_bytes()).hexdigest()
    assert provenance["policy_sha256"] and provenance["rules_version"] and provenance["run_at"]


# Each limit is tested at the limit and one pixel past it, in a tile of 10,000 pixels.
@pytest.mark.parametrize(
    ("rule", "layer", "value", "count", "status"),
    [
        ("R3", "B04", -9999, 500, PASS),
        ("R3", "B04", -9999, 501, WARN),
        ("R3", "B04", -9999, 3000, WARN),
        ("R3", "B04", -9999, 3001, FAIL),
        ("R3", "Fmask", 255, 3001, FAIL),
        ("R4", "B04", -500, 10, PASS),
        ("R4", "B04", -500, 11, WARN),
        ("R4", "B04", 11000, 100, WARN),
        ("R4", "B04", 11000, 101, FAIL),
        ("R5", "B04", 12000, 50, PASS),
        ("R5", "B04", 12000, 51, WARN),
        ("R5", "B04", 12000, 501, FAIL),
        ("R6", "Fmask", 1 << 1, 2000, PASS),
        ("R11", BANDS, 0, 10, PASS),
        ("R11", BANDS, 0, 11, WARN),
        ("R11", BANDS, 0, 501, FAIL),
        # Full rows of 100 pixels: thinner than 3 rows does not count.
        ("R12", "B04", 0, 200, PASS),
        ("R12", "B04", 0, 300, WARN),
        ("R12", "B04", 0, 500, WARN),
        ("R12", ["B02", "B04"], 0, 600, FAIL),
        ("R6", "Fmask", 1 << 1, 2001, WARN),
        ("R6", "Fmask", 1 << 3, 6001, FAIL),
        ("R6", "Fmask", 1 << 5, 6001, PASS),
        ("R6", "Fmask", 224, 6001, PASS),  # NASA's example: high aerosol over water
    ],
)
def test_pixel_limits(tmp_path, rule, layer, value, count, status):
    record, checks = check(tmp_path, edit=setter(layer, count, value))
    assert checks[rule]["status"] == status
    assert record["status"] == status
    assert record["reasons"] == ([] if status == PASS else [rule])


@pytest.mark.parametrize(
    ("count", "status"), [(500, PASS), (501, WARN), (9000, WARN), (9001, FAIL), (10000, FAIL)]
)
def test_partly_covered_landsat_tile_goes_to_review(tmp_path, count, status):
    gid = "HLS.L30.T36RXV.2026001T081035.v2.0"
    write_granule(tmp_path / "in", gid, bands=L30_BANDS, edit=setter("B04", count, -9999))
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY))
    record = json.loads((tmp_path / "out" / "records" / f"{gid}.json").read_text("utf-8"))
    r3 = next(c for c in record["checks"] if c["rule"] == "R3")
    assert record["status"] == r3["status"] == status


def test_mask_marks_the_right_pixels_and_keeps_the_grid(tmp_path):
    def edit(layers):
        layers["B02"][0, 0] = -9999
        layers["B03"][0, 1] = -500
        layers["B04"][0, 2] = 12000
        layers["Fmask"][0, 3] = 1 << 1
        layers["Fmask"][0, 4] = 1 << 3
        for band in BANDS:
            layers[band][0, 5] = 0

    record, _ = check(tmp_path, edit=edit)
    with rasterio.open(tmp_path / "out" / record["mask"]) as mask:
        data, grid = mask.read(1), (mask.crs, mask.transform, mask.shape)
    with rasterio.open(tmp_path / "in" / f"{GID}.B04.tif") as source:
        assert grid == (source.crs, source.transform, source.shape)
    assert data[0, :7].tolist() == [1, 2, 4, 8, 16, 32, 0]
    assert np.count_nonzero(data) == 6
    assert record["score"] == round(100 * 9994 / 10000, 1)


def test_scattered_zeros_in_one_band_are_normal(tmp_path):
    def edit(layers):  # like dark water: many zeros, but no solid patch in any one band
        layers["B04"][::2, ::2] = 0
        layers["B8A"][1::2, ::2] = 0

    record, checks = check(tmp_path, edit=edit)
    assert checks["R12"]["measured_pct"] == 0
    assert record["status"] == PASS


def test_gap_in_one_band_is_masked_and_not_usable(tmp_path):
    def edit(layers):
        layers["B04"][10:20, 10:20] = 0
        layers["Fmask"][10:20, 10:15] = 1 << 5  # the rule also looks at water

    record, checks = check(tmp_path, edit=edit)
    assert (checks["R12"]["status"], checks["R12"]["measured_pct"]) == (WARN, 1)
    assert "B04" in checks["R12"]["detail"]
    assert record["score"] == 99
    with rasterio.open(tmp_path / "out" / record["mask"]) as mask:
        assert np.count_nonzero(mask.read(1) == 1 << record["mask_bits"]["zero_filled"]) == 100


def test_both_kinds_of_gap_are_told_apart(tmp_path):
    def edit(layers):
        for band in BANDS:
            layers[band][:5, :20] = 0
        layers["B04"][50:60, 50:60] = 0

    _, checks = check(tmp_path, edit=edit)
    assert (checks["R11"]["measured_pct"], checks["R12"]["measured_pct"]) == (1, 1)
    assert checks["R12"]["detail"] == "zeros in some bands only, found in B04"


def flat(layers):
    """Even land with a step in brightness, as at the edge of a field."""
    for band in BANDS:
        layers[band][:] = 1000 + layers[band] % 50
        layers[band][50:] *= 2


@pytest.mark.parametrize(
    ("lines", "gain", "status"),
    [
        (np.s_[::8], 0.9, WARN),
        (np.s_[:, ::10], 1.1, WARN),
        (np.s_[::8], 0.98, PASS),  # fainter than min_contrast
        (np.s_[40:41], 0.5, PASS),  # one line is not a pattern
        (np.arange(100) % 20 < 2, 0.9, WARN),
        (np.arange(100) % 20 < 5, 1.1, WARN),
        (np.arange(100) % 20 < 6, 0.9, PASS),  # wider than max_width
        (np.ix_(np.arange(100) % 20 < 4, np.arange(100) < 57), 0.8, PASS),  # fields, not stripes
        (np.s_[:], 0.5, PASS),
    ],
)
def test_stripes(tmp_path, lines, gain, status):
    def edit(layers):
        flat(layers)
        layers["B04"][lines] = (layers["B04"][lines] * gain).astype(np.int16)

    record, checks = check(tmp_path, edit=edit)
    assert checks["R10"]["status"] == status
    # Not the tile's verdict: these colours are not real land, so R13 may object.
    assert ("R10" in record["reasons"]) == (status == WARN)
    assert "fail_pct" not in checks["R10"]


def test_empty_tile_fails_without_dividing_by_zero(tmp_path):
    record, checks = check(tmp_path, edit=setter("B04", 10000, -9999))
    assert (record["status"], record["score"]) == (FAIL, 0.0)
    assert [checks[r]["status"] for r in ("R4", "R5", "R6", "R10")] == [NOT_RUN] * 4


@pytest.mark.parametrize(
    ("skip", "status"), [(("VZA",), WARN), (("B04",), FAIL), (("Fmask",), FAIL)]
)
def test_missing_layers(tmp_path, skip, status):
    record, checks = check(tmp_path, skip=skip)
    assert record["status"] == checks["R1"]["status"] == status
    assert skip[0] in checks["R1"]["detail"]


def test_wrong_band_type_fails(tmp_path):
    def edit(layers):
        layers["B04"] = layers["B04"].astype(np.float32)

    assert check(tmp_path, edit=edit)[1]["R1"]["status"] == FAIL


@pytest.mark.parametrize("grid", [{"crs": "EPSG:32637"}, {"crs": "EPSG:3857"}, {"resolution": 10}])
def test_wrong_grid_fails_with_zero_score(tmp_path, grid):
    record, checks = check(tmp_path, **grid)
    assert (record["status"], record["score"], record["mask"]) == (FAIL, 0.0, None)
    assert checks["R2"]["status"] == FAIL
    assert record["reasons"] == ["R2"]


def test_utm_is_recognised_without_an_epsg_code():
    text = "+proj=tmerc +lat_0=0 +lon_0=33 +k=0.9996 +x_0=500000 +y_0=0 +ellps=WGS84 +units=m"
    crs = CRS.from_string(text)
    assert crs.to_epsg() != 32636
    assert utm_zone(crs) == 36
    assert utm_zone(CRS.from_epsg(3857)) is None


@pytest.mark.parametrize("damage", ["garbage", "truncated"])
def test_unreadable_file_does_not_stop_the_batch(tmp_path, damage):
    source = write_granule(tmp_path / "in", granule_id(1), seed=1)
    write_granule(source, granule_id(4), seed=2)
    bad = source / f"{granule_id(1)}.B04.tif"
    raw = bad.read_bytes()
    bad.write_bytes(b"not a tiff" if damage == "garbage" else raw[: len(raw) // 2])
    result = run_batch(source, tmp_path / "out", load_policy(POLICY))
    tiles = [f["properties"] for f in result["features"]]
    assert [t["status"] for t in tiles] == [FAIL, PASS]
    assert tiles[0]["reasons"] == ["R1"]


@pytest.mark.parametrize(
    ("second_id", "second_seed", "status"),
    [(granule_id(4), 1, WARN), (granule_id(1), 1, WARN), (granule_id(1), 2, FAIL)],
)
def test_duplicates(tmp_path, second_id, second_seed, status):
    write_granule(tmp_path / "in" / "a", granule_id(1), seed=1)
    write_granule(tmp_path / "in" / "b", second_id, seed=second_seed)
    result = run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY))
    tiles = [f["properties"] for f in result["features"]]
    assert [(t["status"], t["reasons"]) for t in tiles] == [(status, ["R7"])] * 2
    assert len({t["record"] for t in tiles}) == 2
    assert all((tmp_path / "out" / t["record"]).is_file() for t in tiles)


def test_required_rule_that_did_not_run_is_a_warning():
    checks = [Check("R1", PASS, ""), Check("R4", NOT_RUN, "")]
    assert decide(checks, ("R1", "R4")) == WARN
    assert decide(checks, ("R1",)) == PASS


def test_rerun_gives_the_same_verdicts_and_masks(tmp_path):
    write_sample_batch(tmp_path / "in")
    runs = []
    for name in ("one", "two"):
        run_batch(tmp_path / "in", tmp_path / name, load_policy(POLICY))
        records = [
            json.loads(p.read_text("utf-8"))
            for p in sorted((tmp_path / name / "records").iterdir())
        ]
        for record in records:
            del record["provenance"]["run_at"]
        runs.append(records)
    assert runs[0] == runs[1]


def test_summary_footprints_are_in_degrees(tmp_path):
    write_granule(tmp_path / "in", GID)
    (tmp_path / "in" / "other.tif").write_bytes(b"")
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY))
    summary = json.loads((tmp_path / "out" / "summary.geojson").read_text("utf-8"))
    lon, lat = summary["features"][0]["geometry"]["coordinates"][0][0]
    assert 33 < lon < 36 and 31 < lat < 32
    assert summary["summary"]["unrecognised_files"] == ["other.tif"]


def test_exit_codes(tmp_path, capsys):
    good, bad = tmp_path / "good", tmp_path / "bad"
    write_granule(good, GID)
    write_sample_batch(bad)
    policy = ["--policy", str(POLICY), "--out"]
    assert main(["check", str(good), *policy, str(tmp_path / "o1")]) == 0
    assert main(["check", str(bad), *policy, str(tmp_path / "o2")]) == 1
    assert "1 PASS, 1 WARN, 4 FAIL" in capsys.readouterr().out
    assert main(["check", str(good), *policy, str(tmp_path / "o1")]) == 2
    assert main(["check", str(tmp_path / "nowhere"), *policy, str(tmp_path / "o3")]) == 2


def test_empty_input_is_an_error(tmp_path):
    (tmp_path / "in").mkdir()
    with pytest.raises(BatchError):
        run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("fail_pct = 30.0", "fail_pct = 3.0"),
        ("fail_pct = 30.0", "fial_pct = 30.0"),
        ("[rules.R3.L30]", "[rules.R3.L31]"),
        ("fail_pct = 90.0", "fail_pct = 3.0"),
        ("cloud_bits = [1]", "cloud_bits = [9]"),
        ('"R6", "R7", ', '"R6", "R15", '),
        ("fail_pct = 60.0", "fail_pct = nan"),
        ('version = "default-10"', "version = "),
    ],
)
def test_invalid_policy_is_refused(tmp_path, old, new):
    text = POLICY.read_text("utf-8")
    assert old in text
    path = tmp_path / "policy.toml"
    path.write_text(text.replace(old, new, 1), "utf-8")
    with pytest.raises(PolicyError):
        load_policy(path)


def test_default_policy_matches_the_sample_bands():
    assert load_policy(POLICY).product.required_bands == {"S30": BANDS, "L30": L30_BANDS}


def test_simulated_tiles_of_both_products(tmp_path):
    write_simulated_tiles(tmp_path / "in", size=360)
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY))
    got = {}
    for path in (tmp_path / "out" / "records").iterdir():
        record = json.loads(path.read_text("utf-8"))
        measured = {c["rule"]: c.get("measured_pct") for c in record["checks"]}
        got[path.name[4:7]] = (record["status"], record["reasons"], measured["R3"])
    assert got["S30"] == (PASS, [], pytest.approx(1, abs=0.1))
    assert got["L30"] == (WARN, ["R3"], pytest.approx(14, abs=0.1))
