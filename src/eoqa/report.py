"""Write one self-contained HTML page that shows every tile, its mask and its verdict."""

import base64
import warnings
from datetime import datetime
from html import escape
from pathlib import Path

import numpy as np
import rasterio
from rasterio.errors import NotGeoreferencedWarning, RasterioError

from .granule import Granule
from .policy import Policy
from .rules import FAIL, MASK_BITS, NOT_RUN, PASS, SEVERITY, WARN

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
MEANING = {PASS: "ready to use", WARN: "needs a person to look", FAIL: "blocked"}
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

CSS = """
:root{color-scheme:light dark;--bg:#f6f7f8;--card:#fff;--ink:#1b1f24;--quiet:#5a636e;
--line:#d9dde2;--pass:#1a7f4b;--warn:#8f5b00;--fail:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#14171b;--card:#1d2126;--ink:#eceff2;
--quiet:#a3adb8;--line:#343b43;--pass:#5fca92;--warn:#f0b849;--fail:#ff8a80}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:1120px;margin:auto;padding:32px 20px 64px}
h1{font-size:28px;line-height:1.2;margin:0 0 8px}h2{font-size:19px;margin:0}
p{margin:0}.quiet{color:var(--quiet);font-size:14px}
.filters,.legend{display:flex;flex-wrap:wrap;gap:8px 16px;margin:20px 0}
.filters{gap:8px}
.filters button{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);
border-radius:6px;padding:7px 14px;cursor:pointer}
.filters button[aria-pressed=true]{border-color:var(--ink);box-shadow:inset 0 0 0 1px var(--ink)}
.legend{font-size:14px;margin:0 0 20px}.legend i{display:inline-block;width:13px;height:13px;
border-radius:3px;margin-right:6px;vertical-align:-2px}
article{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr) minmax(0,1.25fr);gap:20px;
background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:0 0 16px}
article[hidden]{display:none}
figure{margin:0}figure img,.none{display:block;width:100%;aspect-ratio:1;border-radius:6px}
.none{display:grid;place-items:center;text-align:center;padding:16px;color:var(--quiet);
border:1px dashed var(--line);font-size:14px}
figcaption{font-size:13px;color:var(--quiet);margin-top:6px}
.verdict{font-weight:700}.PASS{color:var(--pass)}.WARN{color:var(--warn)}.FAIL{color:var(--fail)}
.id{font:12px/1.5 ui-monospace,Consolas,monospace;color:var(--quiet);overflow-wrap:anywhere}
.why{margin:12px 0;padding-left:20px;overflow-wrap:anywhere}.why li{margin:4px 0}
details{margin-top:12px;font-size:14px}summary{cursor:pointer}
table{border-collapse:collapse;width:100%;margin-top:8px}
th,td{text-align:left;vertical-align:top;padding:5px 10px 5px 0;border-top:1px solid var(--line)}
td{overflow-wrap:anywhere}
.sim{border:1px solid var(--line);border-radius:4px;padding:1px 6px;font-size:13px}
@media(max-width:820px){article{grid-template-columns:1fr 1fr}.text{grid-column:1/-1}}
@media print{article{break-inside:avoid}.filters{display:none}}
"""

SCRIPT = """
const buttons=[...document.querySelectorAll('.filters button')];
buttons.forEach(b=>b.onclick=()=>{buttons.forEach(o=>o.setAttribute('aria-pressed',o===b));
document.querySelectorAll('article').forEach(a=>{
a.hidden=b.dataset.show!=='ALL'&&a.dataset.status!==b.dataset.show})});
"""


def _data_uri(pixels: np.ndarray, driver: str, **options) -> str:
    bands, height, width = pixels.shape
    with warnings.catch_warnings(), rasterio.MemoryFile() as memory:
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with memory.open(
            driver=driver, width=width, height=height, count=bands, dtype="uint8", **options
        ) as dst:
            dst.write(pixels)
        encoded = base64.b64encode(memory.read()).decode()
    return f"data:image/{driver.lower()};base64,{encoded}"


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


def _figure(pixels: np.ndarray | None, caption: str, alt: str, missing: str, **encoding) -> str:
    if pixels is None:
        body = f'<div class="none">{escape(missing)}</div>'
    else:
        body = f'<img alt="{escape(alt)}" src="{_data_uri(pixels, **encoding)}">'
    return f"<figure>{body}<figcaption>{escape(caption)}</figcaption></figure>"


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
    source = _figure(
        colour, "Tile in natural colour", f"{title}, natural colour",
        "No image: the colour bands are missing or unreadable", driver="JPEG", QUALITY=82,
    )  # fmt: skip
    mask = _figure(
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
    buttons = f'<button data-show="ALL" aria-pressed="true">All {total}</button>' + "".join(
        f'<button data-show="{status}" aria-pressed="false">'
        f'<span class="{status}">{status}</span> {counts[status]}</button>'
        for status in (FAIL, WARN, PASS)
    )
    legend = "".join(
        f'<span><i style="background:rgb{rgb}"></i>{name}</span>' for name, rgb in REASONS.values()
    )
    run_at = datetime.fromisoformat(summary["run_at"])
    ignored = len(summary["unrecognised_files"])
    with open(out / "report.html", "w", encoding="utf-8", newline="\n") as page:
        page.write(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tile quality report</title><style>{CSS}</style></head><body><main>
<h1>{counts[PASS]} of {total} tiles {"is" if counts[PASS] == 1 else "are"} ready to use</h1>
<p class="quiet">Checked {run_at.day} {run_at:%B %Y, %H:%M} UTC with policy
{escape(summary["policy_version"])} and rules {escape(summary["rules_version"])}.
{f"{ignored} files were ignored because their names are not HLS names." if ignored else ""}</p>
<div class="filters">{buttons}</div>
<div class="legend">{legend}</div>
""")
        for record, granule in ordered:
            page.write(_article(record, granule, out, policy) + "\n")
        page.write(f"</main><script>{SCRIPT}</script></body></html>\n")
