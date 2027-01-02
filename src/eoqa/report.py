"""Write one self-contained HTML page that shows every tile, its mask and its verdict."""

from datetime import datetime
from html import escape
from pathlib import Path

import numpy as np
import rasterio
from rasterio.errors import RasterioError

from imageqa.checks import NOT_RUN, PASS, SEVERITY
from imageqa.page import MEANING, figure, write_page

from .granule import Granule
from .policy import Policy
from .rules import MASK_BITS

PREVIEW_SIZE = 480
TRUE_COLOUR = ("B04", "B03", "B02")  # red, green, blue in both S30 and L30
BRIGHTEST = 0.30  # reflectance shown as full brightness, the same for every tile

SATELLITES = {"S30": "Sentinel-2", "L30": "Landsat"}
RULE_NAMES = {
    "R1": "Files and metadata",
    "R2": "Projection and grid",
    "R3": "Missing pixels",
    "R4": "Impossible values",
    "R5": "Saturated pixels",
    "R6": "Cloud and shadow",
    "R7": "Duplicates",
    "R8": "Shift",
    "R9": "Season",
    "R10": "Stripes",
    "R11": "Unmarked gaps",
    "R12": "Gaps in one band",
    "R13": "Band order",
    "R14": "Single strip",
}
# Painted in this order, so a later reason covers an earlier one.
REASONS = {
    "season": ("Unusual for the season", (150, 176, 32)),
    "stripe": ("Stripe", (214, 88, 178)),
    "cloud": ("Cloud", (59, 130, 214)),
    "cloud_shadow": ("Cloud shadow", (122, 78, 163)),
    "saturated": ("Saturated", (240, 165, 0)),
    "impossible_value": ("Impossible value", (208, 32, 60)),
    "zero_filled": ("Zeros not marked as missing", (0, 140, 130)),
    "missing": ("Missing", (70, 72, 78)),
}


def _read_small(path: Path) -> np.ndarray:
    with rasterio.open(path) as src:
        scale = min(1, PREVIEW_SIZE / max(src.shape))
        shape = tuple(max(1, round(side * scale)) for side in src.shape)
        return src.read(1, out_shape=shape)


def _true_colour(granule: Granule, policy: Policy) -> np.ndarray | None:
    """Red, green and blue as 8-bit values, or None if they cannot be shown."""
    try:
        bands = [_read_small(granule.layers[name]) for name in TRUE_COLOUR]
    except (KeyError, RasterioError, OSError):
        return None
    if len({band.shape for band in bands}) > 1:
        return None
    value = np.stack(bands).astype(np.float32) * policy.product.scale / BRIGHTEST
    return (255 * np.clip(value, 0, 1) ** (1 / 1.4)).astype(np.uint8)


def _paint_mask(mask: np.ndarray, colour: np.ndarray | None) -> np.ndarray:
    """Reasons in colour over a faded grey copy of the tile."""
    if colour is not None and colour.shape[1:] == mask.shape:
        grey = 195 + colour.mean(axis=0) * 50 / 255
    else:
        grey = np.full(mask.shape, 235)
    painted = np.repeat(grey[None].astype(np.uint8), 3, axis=0)
    for name, (_, rgb) in REASONS.items():
        painted[:, (mask >> MASK_BITS[name]) & 1 == 1] = np.array(rgb, np.uint8)[:, None]
    return painted


def _is_simulated(granule: Granule) -> bool:
    for path in granule.layers.values():
        try:
            with rasterio.open(path) as src:
                return src.tags().get("SIMULATED") == "YES"
        except (RasterioError, OSError):
            continue
    return False


def _measured(check: dict) -> str:
    if "measured_px" in check:
        limits = f"review above {check['warn_px']:g}, block above {check['fail_px']:g}"
        return f"{check['measured_px']:g} pixels, {check['detail']} ({limits})"
    if "measured_pct" not in check:
        return check["detail"]
    # Show enough digits that a value just over a limit does not look equal to it.
    limits = f"review above {check['warn_pct']:g}%"
    if "fail_pct" in check:
        limits += f", block above {check['fail_pct']:g}%"
    explained = check["rule"] in ("R9", "R10", "R13", "R14") and check["measured_pct"]
    extra = f" {check['detail']}" if explained else ""
    return f"{check['measured_pct']:.4g}%{extra} ({limits})"


def _article(record: dict, granule: Granule, out: Path, policy: Policy) -> str:
    colour = _true_colour(granule, policy)
    painted = _paint_mask(_read_small(out / record["mask"]), colour) if record["mask"] else None
    taken = datetime.strptime(granule.time, "%Y%jT%H%M%S")
    title = f"{SATELLITES[granule.product]}, {taken.day} {taken:%B %Y}"
    status = record["status"]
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
    simulated = ' <span class="sim">Simulated data</span>' if _is_simulated(granule) else ""
    folder = record["provenance"]["source_folder"]
    subfolder = "" if folder == "." else f'<p class="id">Folder: {escape(folder)}</p>\n'
    usable = (
        f"{record['score']:g}% of pixels are usable." if painted is not None
        else "Its pixels were not checked."
    )  # fmt: skip
    source = figure(
        colour, "Tile in natural colour", f"{title}, natural colour",
        "No image: the colour bands are missing or unreadable", driver="JPEG", QUALITY=82,
    )  # fmt: skip
    mask = figure(
        painted, "What was flagged", f"{title}, flagged pixels",
        "No mask: the tile was blocked before its pixels were checked", driver="PNG",
    )  # fmt: skip
    return f"""<article data-status="{status}">
{source}
{mask}
<div class="text">
<p class="verdict {status}">{status}: {MEANING[status]}</p>
<h2>{escape(title)}{simulated}</h2>
<p class="id">{escape(record["granule_id"])}</p>
{subfolder}<ul class="why">{why or "<li>No problems found.</li>"}</ul>
<p>{usable}</p>
<details><summary>All checks</summary><table>
<tr><th>Rule</th><th>Check</th><th>Result</th><th>Measured</th></tr>{rows}</table></details>
</div>
</article>"""


def write_report(
    out: Path, tiles: list[tuple[dict, Granule]], summary: dict, policy: Policy
) -> None:
    """tiles holds (record, granule). Blocked tiles come first, then those to review."""
    ordered = sorted(tiles, key=lambda t: (-SEVERITY[t[0]["status"]], t[0]["granule_id"]))
    counts, total = summary["counts"], len(tiles)
    verb = "is" if counts[PASS] == 1 else "are"
    ignored = len(summary["unrecognised_files"])
    write_page(
        out / "report.html",
        title="Tile quality report",
        heading=f"{counts[PASS]} of {total} tiles {verb} ready to use",
        summary=summary,
        note=f"{ignored} files were ignored because their names are not HLS names."
        if ignored
        else "",
        legend=REASONS.values(),
        articles=(_article(record, granule, out, policy) for record, granule in ordered),
    )
