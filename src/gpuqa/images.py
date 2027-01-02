"""Find images on disk and read and write their pixels.

Folders say where an image comes from: model/driver/scene.png, or model/driver/card/scene.png when
several cards of one model are checked.
"""

import struct
import warnings
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import ColorInterp
from rasterio.errors import NotGeoreferencedWarning


@dataclass(frozen=True)
class Image:
    id: str  # its path without .png
    model: str
    driver: str
    card: str | None
    scene: str
    path: Path


def find_images(root: Path, cards: bool) -> tuple[list[Image], list[Path]]:
    """Return the images, plus the files that are not in a known place or not PNG files."""
    images, unrecognised = [], []
    for path in sorted(p for p in Path(root).rglob("*") if p.is_file()):
        parts = path.relative_to(root).parts
        if path.suffix.lower() != ".png" or not (len(parts) == 3 or cards and len(parts) == 4):
            unrecognised.append(path)
            continue
        card = parts[2] if len(parts) == 4 else None
        name = path.relative_to(root).with_suffix("").as_posix()
        images.append(Image(name, parts[0], parts[1], card, path.stem, path))
    return images, unrecognised


def _check_png(data: bytes) -> None:
    """Raise ValueError unless every part of a PNG file is there and matches its checksum.

    The reader fills in missing pixels without an error, which would look like a faulty card.
    """
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    at = 8
    while at + 12 <= len(data):
        (length,) = struct.unpack(">I", data[at : at + 4])
        end = at + 12 + length
        if data[end - 4 : end] != struct.pack(">I", zlib.crc32(data[at + 4 : end - 4])):
            break
        if data[at + 4 : at + 8] == b"IEND":
            return
        at = end
    raise ValueError("the file is damaged or incomplete")


def read_rgb(path: Path) -> np.ndarray:
    """Red, green and blue. Raises ValueError, RasterioError or OSError if that is impossible."""
    _check_png(path.read_bytes())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with rasterio.open(path, driver="PNG") as src:
            if src.dtypes[0] != "uint8":
                raise ValueError("more than 8 bits per colour")
            if src.count >= 3:
                return src.read((1, 2, 3))
            # Frames with few colours, such as a black one, are often saved in a compact form.
            values = src.read(1)
            if src.colorinterp[0] == ColorInterp.palette:
                table = np.zeros((256, 3), np.uint8)
                for index, colour in src.colormap(1).items():
                    table[index] = colour[:3]
                return table[values].transpose(2, 0, 1)
            bits = int(src.tags(1, ns="IMAGE_STRUCTURE").get("NBITS", 8))
            grey = values.astype(np.uint16) * 255 // (2**bits - 1)
            return np.repeat(grey.astype(np.uint8)[None], 3, axis=0)


def write_mask(path: Path, mask: np.ndarray) -> None:
    height, width = mask.shape
    path.parent.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with rasterio.open(
            path, "w", driver="PNG", dtype="uint8", count=1, height=height, width=width
        ) as dst:
            dst.write(mask.astype(np.uint8), 1)


def read_mask(path: Path) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with rasterio.open(path) as src:
            return src.read(1) > 0
