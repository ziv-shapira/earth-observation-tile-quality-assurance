import re
from pathlib import Path

from eoqa.batch import run_batch
from eoqa.policy import load_policy
from eoqa.synth import granule_id, write_granule, write_sample_batch

POLICY = Path(__file__).parents[1] / "policies" / "default.toml"


def report(tmp_path):
    run_batch(tmp_path / "in", tmp_path / "out", load_policy(POLICY))
    return (tmp_path / "out" / "report.html").read_text("utf-8")


def test_report_shows_every_tile_worst_first(tmp_path):
    write_sample_batch(tmp_path / "in")
    page = report(tmp_path)
    assert re.findall(r'<article data-status="(\w+)"', page) == ["FAIL"] * 4 + ["WARN", "PASS"]
    assert all(granule_id(day) in page for day in (1, 4, 7, 10, 13, 16))
    assert "1 of 6 tiles is ready to use" in page
    assert page.count("% (review above 20%, block above 60%)</li>") == 2
    assert page.count("Simulated data</span>") == 6
    assert "all layers: in UTM zone 37, but the tile ID says 36" in page
    assert page.count("Its pixels were not checked.") == 2
    # The tile without B04 has no image; it and the wrong-zone tile have no mask.
    assert (page.count("data:image/jpeg"), page.count("data:image/png")) == (5, 4)


def test_report_needs_no_other_files(tmp_path):
    write_granule(tmp_path / "in", granule_id())
    page = report(tmp_path)
    assert not re.search(r"https?://|<link|<script src|@import|url\(", page)
    assert all(src.startswith("data:") for src in re.findall(r'src="([^"]{5})', page))


def test_report_survives_an_unreadable_band_and_escapes_text(tmp_path):
    source = write_granule(tmp_path / "in" / "a&b", granule_id())
    (source / f"{granule_id()}.B04.tif").write_bytes(b"not a tiff")
    page = report(tmp_path)
    assert "No image" in page and "No mask" in page
    assert "Folder: a&amp;b<" in page and "a&b" not in page
