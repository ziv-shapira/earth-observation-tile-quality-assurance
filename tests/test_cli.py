import webbrowser

import pytest

from eoqa.cli import main
from eoqa.synth import granule_id, write_granule


@pytest.fixture(autouse=True)
def elsewhere(tmp_path, monkeypatch):
    """Run every command from an empty folder, and never open a browser."""
    opened = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(webbrowser, "open", opened.append)
    return opened


def test_demo_makes_checks_and_opens(tmp_path, elsewhere, capsys):
    assert main(["demo"]) == 0  # bad sample tiles are expected, so this is not a failure
    report = tmp_path / "out" / "demo" / "results" / "report.html"
    assert elsewhere == [report.as_uri()]
    assert "Cloud and shadow (R6)" in capsys.readouterr().out


def test_demo_can_run_again_without_touching_the_first(tmp_path, elsewhere):
    main(["demo", "--no-open"])
    first = (tmp_path / "out" / "demo" / "results" / "report.html").read_bytes()
    assert main(["demo", "--no-open"]) == 0
    assert (tmp_path / "out" / "demo" / "results" / "report.html").read_bytes() == first
    assert (tmp_path / "out" / "demo-2" / "results" / "report.html").is_file()
    assert elsewhere == []


def test_check_needs_only_a_folder(tmp_path):
    write_granule(tmp_path / "tiles", granule_id())
    assert [main(["check", "tiles"]) for _ in range(2)] == [0, 0]
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["tiles", "tiles-2"]


def test_no_command_shows_help(capsys):
    assert main([]) == 2
    assert "demo" in capsys.readouterr().out
