"""Rebuild docs/index.html, the sample report that GitHub Pages shows."""

import tempfile
from pathlib import Path

from eoqa.batch import run_batch
from eoqa.policy import DEFAULT_POLICY, load_policy
from eoqa.synth import write_sample_batch

PAGE = Path(__file__).resolve().parents[1] / "docs" / "index.html"
PROJECT = "https://github.com/ziv-shapira/earth-observation-tile-quality-assurance"
NOTE = (
    '<p class="quiet" style="margin-bottom:16px">Sample report from '
    f'<a href="{PROJECT}" style="color:inherit">Earth observation tile quality assurance</a>, '
    "a tool that checks satellite tiles before they are used. "
    "These six tiles are simulated, and four are bad on purpose.</p>\n"
)

with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    write_sample_batch(root / "tiles")
    run_batch(root / "tiles", root / "results", load_policy(DEFAULT_POLICY))
    page = (root / "results" / "report.html").read_text("utf-8")
start, found, rest = page.partition("<main>\n")
if not found:
    raise SystemExit("The report's layout has changed: update this script.")
PAGE.write_text(start + found + NOTE + rest, "utf-8", newline="\n")
print(f"Wrote {PAGE}")
