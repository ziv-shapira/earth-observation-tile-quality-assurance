"""The report: one self-contained HTML page with every image, its mask and its verdict."""

import base64
import warnings
from collections.abc import Iterable
from datetime import datetime
from html import escape
from pathlib import Path

import numpy as np
import rasterio
from rasterio.errors import NotGeoreferencedWarning

from .checks import FAIL, PASS, WARN

MEANING = {PASS: "ready to use", WARN: "needs a person to look", FAIL: "blocked"}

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


def data_uri(pixels: np.ndarray, driver: str, **options) -> str:
    bands, height, width = pixels.shape
    with warnings.catch_warnings(), rasterio.MemoryFile() as memory:
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with memory.open(
            driver=driver, width=width, height=height, count=bands, dtype="uint8", **options
        ) as dst:
            dst.write(pixels)
        encoded = base64.b64encode(memory.read()).decode()
    return f"data:image/{driver.lower()};base64,{encoded}"


def figure(pixels: np.ndarray | None, caption: str, alt: str, missing: str, **encoding) -> str:
    if pixels is None:
        body = f'<div class="none">{escape(missing)}</div>'
    else:
        body = f'<img alt="{escape(alt)}" src="{data_uri(pixels, **encoding)}">'
    return f"<figure>{body}<figcaption>{escape(caption)}</figcaption></figure>"


def write_page(
    path: Path,
    title: str,
    heading: str,
    summary: dict,
    note: str,
    legend: Iterable[tuple[str, tuple]],
    articles: Iterable[str],
    extra_css: str = "",
) -> None:
    """legend holds (name, colour). Articles are written one by one, to save memory."""
    counts = summary["counts"]
    total = sum(counts.values())
    buttons = f'<button data-show="ALL" aria-pressed="true">All {total}</button>' + "".join(
        f'<button data-show="{status}" aria-pressed="false">'
        f'<span class="{status}">{status}</span> {counts[status]}</button>'
        for status in (FAIL, WARN, PASS)
    )
    colours = "".join(
        f'<span><i style="background:rgb{rgb}"></i>{name}</span>' for name, rgb in legend
    )
    run_at = datetime.fromisoformat(summary["run_at"])
    with open(path, "w", encoding="utf-8", newline="\n") as page:
        page.write(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{CSS}{extra_css}</style></head><body><main>
<h1>{heading}</h1>
<p class="quiet">Checked {run_at.day} {run_at:%B %Y, %H:%M} UTC with policy
{escape(summary["policy_version"])} and rules {escape(summary["rules_version"])}.
{note}</p>
<div class="filters">{buttons}</div>
<div class="legend">{colours}</div>
""")
        for article in articles:
            page.write(article + "\n")
        page.write(f"</main><script>{SCRIPT}</script></body></html>\n")
