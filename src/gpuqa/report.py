"""Write the report for graphics card images."""

from html import escape
from pathlib import Path

import numpy as np

from imageqa.checks import NOT_RUN, PASS, SEVERITY
from imageqa.page import MEANING, figure, write_page

from .images import Image, read_mask, read_rgb
from .rules import UNREADABLE

PREVIEW_SIZE = 480
CHANGED = (208, 32, 60)
RULE_NAMES = {"G1": "Readable image", "G2": "Comparison with a correct image"}
# Images have their own shape here; satellite tiles are always square.
EXTRA_CSS = """
figure img,.none{aspect-ratio:auto}.none{min-height:160px}
figure img{border:1px solid var(--line)}details figure{margin:12px 0}
"""


def _steps(shape: tuple) -> int:
    return max(1, -(-max(shape) // PREVIEW_SIZE))


def _small(image: Image | None) -> np.ndarray | None:
    if image is None:
        return None
    try:
        pixels = read_rgb(image.path)
    except UNREADABLE:
        return None
    step = _steps(pixels.shape[1:])
    return pixels[:, ::step, ::step]


def _paint(mask: np.ndarray, colour: np.ndarray) -> np.ndarray:
    """Changed pixels in colour over a faded grey copy. Single pixels stay visible."""
    step = _steps(mask.shape)
    rows, columns = (np.arange(0, side, step) for side in mask.shape)
    small = np.maximum.reduceat(np.maximum.reduceat(mask, rows, axis=0), columns, axis=1)
    grey = (195 + colour.mean(axis=0) * 50 / 255).astype(np.uint8)
    painted = np.repeat(grey[None], 3, axis=0)
    painted[:, small] = np.array(CHANGED, np.uint8)[:, None]
    return painted


def _measured(check: dict) -> str:
    if "measured_pct" not in check:
        return check["detail"]
    return (
        f"{check['measured_pct']:.4g}% of {check['detail']} (review above {check['warn_pct']:g}%)"
    )


def _article(record: dict, image: Image, reference: Image | None, out: Path) -> str:
    colour, status = _small(image), record["status"]
    painted = _paint(read_mask(out / record["mask"]), colour) if record["mask"] else None
    why = "".join(
        f"<li><strong>{RULE_NAMES[c['rule']]}:</strong> {escape(_measured(c))}</li>"
        for c in record["checks"]
        if c["rule"] in record["reasons"]
    )
    rows = "".join(
        f"<tr><td>{c['rule']}</td><td>{RULE_NAMES[c['rule']]}</td>"
        f"<td>{'not run' if c['status'] == NOT_RUN else c['status']}</td>"
        f"<td>{escape(_measured(c))}</td></tr>"
        for c in record["checks"]
    )
    drawn = figure(
        colour, "Image from the card", f"{image.scene}, checked image",
        "No image: it cannot be read", driver="JPEG", QUALITY=85,
    )  # fmt: skip
    flagged = figure(
        painted, "What changed", f"{image.scene}, changed pixels",
        "No mask: the image was not compared", driver="PNG",
    )  # fmt: skip
    correct = ""
    if reference:
        caption = f"Correct image, driver {reference.driver}"
        correct = figure(
            _small(reference), caption, f"{image.scene}, correct image",
            "The correct image cannot be read", driver="JPEG", QUALITY=85,
        )  # fmt: skip
        correct = f"<details><summary>Correct image</summary>{correct}</details>"
    card = f", card {escape(image.card)}" if image.card else ""
    return f"""<article data-status="{status}">
{drawn}
{flagged}
<div class="text">
<p class="verdict {status}">{status}: {MEANING[status]}</p>
<h2>{escape(image.scene)}</h2>
<p>{escape(image.model)}, driver {escape(image.driver)}{card}</p>
<ul class="why">{why or "<li>No problems found.</li>"}</ul>
{correct}
<details><summary>All checks</summary><table>
<tr><th>Rule</th><th>Check</th><th>Result</th><th>Measured</th></tr>{rows}</table></details>
</div>
</article>"""


def write_report(out: Path, images: list[tuple[dict, Image, Image | None]], summary: dict) -> None:
    """images holds (record, image, correct image). Those that need a person come first."""
    ordered = sorted(images, key=lambda t: (-SEVERITY[t[0]["status"]], t[0]["image_id"]))
    passed, total = summary["counts"][PASS], len(images)
    ignored = len(summary["unrecognised_files"]) + len(summary["unrecognised_correct_files"])
    write_page(
        out / "report.html",
        title="Graphics card image report",
        heading=f"{passed} of {total} images passed",
        summary=summary,
        note=f"{ignored} files were ignored because of their place or type." if ignored else "",
        legend=[("Changed pixels", CHANGED)],
        articles=(_article(record, image, reference, out) for record, image, reference in ordered),
        extra_css=EXTRA_CSS,
    )
