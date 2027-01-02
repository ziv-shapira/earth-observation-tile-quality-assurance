import hashlib
import json
import struct
import warnings
import zlib

import numpy as np
import pytest
import rasterio
from rasterio.errors import NotGeoreferencedWarning

from gpuqa.batch import run_batch
from gpuqa.cli import main
from gpuqa.images import read_mask, read_rgb
from gpuqa.policy import DEFAULT_POLICY, load_policy
from imageqa.files import BatchError
from imageqa.policy import PolicyError

SIZE = 100  # so that 10 pixels are exactly the limit of 0.1%


def scene(size=SIZE):
    return np.random.default_rng(1).integers(50, 200, (3, size, size), dtype=np.uint8)


def write(path, pixels):
    path.parent.mkdir(parents=True, exist_ok=True)
    count, height, width = pixels.shape
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with rasterio.open(
            path, "w", driver="PNG", dtype=pixels.dtype, count=count, height=height, width=width
        ) as dst:
            dst.write(pixels)


def changed(count, levels, band=1):
    pixels = scene()
    pixels[band].reshape(-1)[:count] += np.uint8(levels)
    return pixels


@pytest.fixture
def check(tmp_path):
    """Check one image and return (record, its G2 result)."""

    def run(pixels, correct, place="cardA/1.0/scene.png"):
        write(tmp_path / "in" / place, pixels)
        for name, reference in correct.items():
            write(tmp_path / "refs" / name, reference)
        result = run_batch(
            tmp_path / "in", tmp_path / "refs", tmp_path / "out", load_policy(DEFAULT_POLICY)
        )
        record = json.loads((tmp_path / "out" / result["images"][0]["record"]).read_text("utf-8"))
        return record, {c["rule"]: c for c in record["checks"]}["G2"]

    return run


SAME, OTHER = "cardA/1.0/scene.png", "cardA/2.0/scene.png"


@pytest.mark.parametrize(
    ("reference", "levels", "count", "status"),
    [
        (SAME, 2, 5000, "PASS"),
        (SAME, 3, 10, "PASS"),
        (SAME, 3, 11, "WARN"),
        (OTHER, 8, 5000, "PASS"),
        (OTHER, 9, 10, "PASS"),
        (OTHER, 9, 11, "WARN"),
    ],
)
@pytest.mark.parametrize("band", [0, 1, 2])
def test_limits(check, reference, levels, count, status, band):
    record, compared = check(changed(count, levels, band), {reference: scene()})
    assert (record["status"], compared["status"]) == (status, status)


def test_darker_pixels_count_too(check):
    record, _ = check(scene(), {SAME: changed(20, 5)})
    assert record["status"] == "WARN"


def test_same_driver_is_preferred_even_if_another_is_closer(check):
    record, compared = check(changed(50, 20), {SAME: scene(), OTHER: changed(50, 20)})
    assert record["status"] == "WARN"
    assert "the same driver" in compared["detail"]


def test_closest_of_several_other_drivers_is_used_and_named(check):
    far, near = "cardA/2.0/scene.png", "cardA/3.0/scene.png"
    record, compared = check(scene(), {far: changed(500, 40), near: scene()})
    assert record["status"] == "PASS"
    assert "another driver (3.0)" in compared["detail"]
    assert record["provenance"]["correct_image"]["driver"] == "3.0"


@pytest.mark.parametrize("name", ["cardB/1.0/scene.png", "cardA/1.0/other.png"])
def test_without_a_matching_correct_image_a_person_looks(check, name):
    record, compared = check(scene(), {name: scene()})
    assert compared["status"] == "NOT_RUN"
    assert (record["status"], record["reasons"], record["mask"]) == ("WARN", ["G2"], None)


def test_other_size_is_flagged(check):
    record, compared = check(scene(), {SAME: scene(80)})
    assert record["status"] == compared["status"] == "WARN"
    assert "100 x 100" in compared["detail"] and "80 x 80" in compared["detail"]


def test_mask_marks_exactly_the_changed_pixels(check, tmp_path):
    record, _ = check(changed(30, 50), {SAME: scene()})
    mask = read_mask(tmp_path / "out" / record["mask"])
    assert mask.sum() == 30 and mask.reshape(-1)[:30].all()


def test_provenance(check, tmp_path):
    place = "cardA/1.0/card-07/scene.png"
    record, _ = check(scene(), {SAME: scene()}, place)
    assert (record["model"], record["driver"], record["card"]) == ("cardA", "1.0", "card-07")
    found, digest = record["provenance"], hashlib.sha256
    assert found["input"]["sha256"] == digest((tmp_path / "in" / place).read_bytes()).hexdigest()
    correct = digest((tmp_path / "refs" / SAME).read_bytes()).hexdigest()
    assert found["correct_image"]["sha256"] == correct
    assert found["policy_sha256"] and found["rules_version"] and found["run_at"]


def test_unreadable_image_fails_and_the_rest_still_runs(tmp_path, capsys):
    write(tmp_path / "in" / "cardA/1.0/good.png", scene())
    write(tmp_path / "refs" / "cardA/1.0/good.png", scene())
    whole = (tmp_path / "in" / "cardA/1.0/good.png").read_bytes()
    (tmp_path / "in" / "cardA/1.0/cut.png").write_bytes(whole[: len(whole) // 2])
    flipped = bytearray(whole)
    flipped[len(whole) // 2] ^= 1
    (tmp_path / "in" / "cardA/1.0/flipped.png").write_bytes(flipped)
    (tmp_path / "in" / "cardA/1.0/text.png").write_text("not an image")
    write(tmp_path / "in" / "cardA/1.0/deep.png", scene().astype(np.uint16))
    args = ["check", str(tmp_path / "in"), "--references", str(tmp_path / "refs")]
    assert main([*args, "--out", str(tmp_path / "out")]) == 1
    printed = capsys.readouterr().out
    assert "1 PASS, 0 WARN, 4 FAIL" in printed
    assert "1 of 5 images passed" in (tmp_path / "out" / "report.html").read_text("utf-8")


def test_unreadable_correct_image_is_not_a_pass(tmp_path):
    write(tmp_path / "in" / SAME, scene())
    (tmp_path / "refs" / SAME).parent.mkdir(parents=True)
    (tmp_path / "refs" / SAME).write_text("not an image")
    result = run_batch(
        tmp_path / "in", tmp_path / "refs", tmp_path / "out", load_policy(DEFAULT_POLICY)
    )
    assert result["images"][0]["status"] == "WARN"


def test_ignored_files_are_reported(tmp_path, capsys):
    write(tmp_path / "in" / SAME, scene())
    write(tmp_path / "in" / "loose.png", scene())
    write(tmp_path / "refs" / SAME, scene())
    (tmp_path / "refs" / "cardA/1.0/scene.jpg").write_text("")
    args = ["check", str(tmp_path / "in"), "--references", str(tmp_path / "refs")]
    assert main([*args, "--out", str(tmp_path / "out")]) == 0
    errors = capsys.readouterr().err
    assert "1 files ignored" in errors and "1 files among the correct images ignored" in errors


def test_batch_that_cannot_start(tmp_path):
    policy = load_policy(DEFAULT_POLICY)
    write(tmp_path / "in" / SAME, scene())
    (tmp_path / "empty").mkdir()
    for references in ("missing", "empty", "in", "in/cardA"):
        with pytest.raises(BatchError):
            run_batch(tmp_path / "in", tmp_path / references, tmp_path / "out", policy)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("min_change = 2", "min_change = 255"),
        ("min_change = 2", "min_change = 2.5"),
        ("warn_pct = 0.1", "warn_pct = 101"),
        ("min_change = 2", "min_chnge = 2"),
        ('"G2"]', '"R6"]'),
    ],
)
def test_invalid_policy_is_refused(tmp_path, old, new):
    text = DEFAULT_POLICY.read_text("utf-8")
    assert old in text
    (tmp_path / "policy.toml").write_text(text.replace(old, new, 1), "utf-8")
    with pytest.raises(PolicyError):
        load_policy(tmp_path / "policy.toml")


def test_report_escapes_names(tmp_path):
    name = "card&A/1.0/a&b.png"
    write(tmp_path / "in" / name, scene())
    write(tmp_path / "refs" / name, scene())
    run_batch(tmp_path / "in", tmp_path / "refs", tmp_path / "out", load_policy(DEFAULT_POLICY))
    page = (tmp_path / "out" / "report.html").read_text("utf-8")
    assert "card&amp;A" in page and "a&b" not in page


def compact_png(bits, colour_type, row, palette=b""):
    """A PNG of one row, written by hand so that its exact form is known."""

    def part(name, data):
        return (
            struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        )

    header = struct.pack(">IIBBBBB", 4, 1, bits, colour_type, 0, 0, 0)
    table = part(b"PLTE", palette) if palette else b""
    pixels = part(b"IDAT", zlib.compress(b"\0" + row))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", header) + table + pixels + part(b"IEND", b"")


COLOURS = bytes([0, 0, 0, 10, 20, 30])


@pytest.mark.parametrize(
    ("data", "red", "blue"),
    [
        (compact_png(8, 0, bytes([0, 7, 200, 255])), [0, 7, 200, 255], [0, 7, 200, 255]),
        (compact_png(1, 0, bytes([0b01010000])), [0, 255, 0, 255], [0, 255, 0, 255]),
        (compact_png(4, 0, bytes([0x01, 0x8F])), [0, 17, 136, 255], [0, 17, 136, 255]),
        (compact_png(8, 3, bytes([0, 1, 1, 0]), COLOURS), [0, 10, 10, 0], [0, 30, 30, 0]),
        (compact_png(1, 3, bytes([0b01100000]), COLOURS), [0, 10, 10, 0], [0, 30, 30, 0]),
    ],
    ids=["grey", "1-bit grey", "4-bit grey", "palette", "1-bit palette"],
)
def test_compact_png_forms_give_the_real_colours(tmp_path, data, red, blue):
    (tmp_path / "compact.png").write_bytes(data)
    pixels = read_rgb(tmp_path / "compact.png")
    assert pixels.shape == (3, 1, 4)
    assert pixels[0, 0].tolist() == red and pixels[2, 0].tolist() == blue
