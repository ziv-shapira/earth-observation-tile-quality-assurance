"""Download four real HLS tiles (about 560 MB) into data/real. No account is needed.

With --earlier, download ten tiles from 2021 to 2025 (about 540 MB) into data/earlier instead.
They are the baseline for the seasonal check of the tile from 23 October 2026.

The tiles are NASA's HLS v2.0, from the public copy on Microsoft's Planetary Computer.
Finished files are skipped, so it is safe to run again.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

API = "https://planetarycomputer.microsoft.com/api"
STORAGE = "https://hls2euwest.blob.core.windows.net/"
ANGLES_AND_MASK = ("Fmask", "SZA", "SAA", "VZA", "VAA")
BANDS = {
    "S30": ("B02", "B03", "B04", "B8A", "B11", "B12"),
    "L30": ("B02", "B03", "B04", "B05", "B06", "B07"),
}
TILES = (
    "HLS.S30.T36RXV.2026296T082011.v2.0",
    "HLS.S30.T36RXV.2026344T082331.v2.0",
    "HLS.L30.T36RXV.2026341T081118.v2.0",
    "HLS.L30.T36RXV.2026324T081727.v2.0",
)
# The two least cloudy Sentinel-2 tiles of each year within 18 days of 23 October.
EARLIER_TILES = (
    "HLS.S30.T36RXV.2021280T081831.v2.0",
    "HLS.S30.T36RXV.2021310T082131.v2.0",
    "HLS.S30.T36RXV.2022285T081901.v2.0",
    "HLS.S30.T36RXV.2022290T081839.v2.0",
    "HLS.S30.T36RXV.2023280T081821.v2.0",
    "HLS.S30.T36RXV.2023285T081809.v2.0",
    "HLS.S30.T36RXV.2024300T081939.v2.0",
    "HLS.S30.T36RXV.2024310T082029.v2.0",
    "HLS.S30.T36RXV.2025281T082601.v2.0",
    "HLS.S30.T36RXV.2025289T081931.v2.0",
)
EARLIER_LAYERS = ("B04", "B8A", "Fmask")  # all that the seasonal check reads
DATA = Path(__file__).resolve().parents[1] / "data"
TIFF_STARTS = (b"II*\0", b"II+\0", b"MM\0*", b"MM\0+")


class DownloadError(RuntimeError):
    pass


def ask(path: str) -> dict:
    try:
        with urllib.request.urlopen(f"{API}/{path}", timeout=60) as response:
            return json.load(response)
    except (OSError, ValueError) as exc:
        raise DownloadError(f"the catalogue did not answer: {exc}") from exc


def download(url: str, key: str, target: Path) -> None:
    if not url.startswith(STORAGE):
        raise DownloadError(f"unexpected address for {target.name}: {url}")
    part = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(f"{url}?{key}", timeout=60) as response, open(part, "wb") as f:
            start = response.read(4)
            if start not in TIFF_STARTS:
                raise DownloadError(f"{target.name} is not a GeoTIFF")
            size = f.write(start)
            while chunk := response.read(1 << 20):
                size += f.write(chunk)
            expected = response.headers.get("Content-Length")
        if expected and size != int(expected):
            raise DownloadError(f"{target.name} was cut short")
        part.replace(target)
    except urllib.error.HTTPError as exc:
        raise DownloadError(f"{target.name}: the server answered {exc.code}") from exc
    except OSError as exc:
        raise DownloadError(f"{target.name}: connection problem: {exc}") from exc
    finally:
        part.unlink(missing_ok=True)
    print(target.name, flush=True)


def fetch(tile: str, layers: tuple[str, ...], out: Path) -> None:
    targets = {layer: out / f"{tile}.{layer}.tif" for layer in layers}
    missing = {layer: target for layer, target in targets.items() if not target.exists()}
    if not missing:
        return
    collection = f"hls2-{tile[4:7].lower()}"
    assets = ask(f"stac/v1/collections/{collection}/items/{tile}")["assets"]
    key = ask(f"sas/v1/token/{collection}")["token"]  # a public, short-lived read key
    for layer, target in missing.items():
        download(assets[layer]["href"], key, target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--earlier", action="store_true", help="fetch the seasonal baseline")
    if parser.parse_args().earlier:
        out, jobs = DATA / "earlier", [(tile, EARLIER_LAYERS) for tile in EARLIER_TILES]
    else:
        out = DATA / "real"
        jobs = [(tile, (*BANDS[tile[4:7]], *ANGLES_AND_MASK)) for tile in TILES]
    out.mkdir(parents=True, exist_ok=True)
    try:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda job: fetch(*job, out), jobs))
    except DownloadError as exc:
        print(f"Stopped: {exc}. Finished files are kept; run this again to continue.")
        return 1
    print(f"Done. The tiles are in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
