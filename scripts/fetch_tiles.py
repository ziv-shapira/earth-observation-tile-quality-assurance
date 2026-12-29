"""Download two real HLS tiles (one S30, one L30) into data/real.

Asks for a NASA Earthdata token, which is used for this run only and never saved.
Finished files are skipped, so it is safe to run again.
"""

import getpass
import sys
import urllib.error
import urllib.request
from pathlib import Path

HOST = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected"
ANGLES_AND_MASK = ("Fmask", "SZA", "SAA", "VZA", "VAA")
TILES = {
    "HLS.S30.T36RXV.2026296T082011.v2.0": ("B02", "B03", "B04", "B8A", "B11", "B12"),
    "HLS.L30.T36RXV.2026133T081035.v2.0": ("B02", "B03", "B04", "B05", "B06", "B07"),
}
OUT = Path(__file__).resolve().parents[1] / "data" / "real"
TIFF_STARTS = (b"II*\0", b"II+\0", b"MM\0*", b"MM\0+")


class DownloadError(RuntimeError):
    pass


def download(url: str, target: Path, token: str) -> None:
    request = urllib.request.Request(url)
    # "Unredirected" keeps the token from being sent on to the storage host.
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    part = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(request, timeout=60) as response, open(part, "wb") as file:
            start = response.read(4)
            if start not in TIFF_STARTS:
                raise DownloadError("NASA sent a sign-in page instead of the file")
            size = file.write(start)
            while chunk := response.read(1 << 20):
                size += file.write(chunk)
            expected = response.headers.get("Content-Length")
        if expected and size != int(expected):
            raise DownloadError("the download was cut short")
        part.replace(target)
    except urllib.error.HTTPError as exc:
        raise DownloadError(f"NASA answered {exc.code} {exc.reason}") from exc
    except OSError as exc:
        raise DownloadError(f"connection problem: {exc}") from exc
    finally:
        part.unlink(missing_ok=True)


def main() -> int:
    jobs = [
        (f"{HOST}/HLS{tile[4:7]}.020/{tile}/{tile}.{layer}.tif", OUT / f"{tile}.{layer}.tif")
        for tile, bands in TILES.items()
        for layer in (*bands, *ANGLES_AND_MASK)
    ]
    todo = [(url, target) for url, target in jobs if not target.exists()]
    if not todo:
        print(f"All {len(jobs)} files are already in {OUT}")
        return 0
    token = getpass.getpass("Paste your Earthdata token (it stays hidden), then press Enter: ")
    token = token.strip()
    if token.count(".") != 2 or not token.isascii() or not token.isprintable() or " " in token:
        print("That does not look like an Earthdata token. Try pasting with a right-click.")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    for number, (url, target) in enumerate(todo, 1):
        print(f"[{number}/{len(todo)}] {target.name}", flush=True)
        try:
            download(url, target, token)
        except DownloadError as exc:
            print(f"Stopped: {exc}. Finished files are kept; run this again to continue.")
            return 1
    print(f"Done. {len(jobs)} files are in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
