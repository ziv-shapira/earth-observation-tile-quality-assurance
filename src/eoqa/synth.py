"""Write small synthetic HLS granules for demos and tests. Not real imagery."""

from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

BANDS = ("B02", "B03", "B04", "B8A", "B11", "B12")
ANGLES = ("SZA", "SAA", "VZA", "VAA")


def granule_id(day: int = 1, tile: str = "36RXV") -> str:
    return f"HLS.S30.T{tile}.2026{day:03d}T082331.v2.0"


def write_granule(
    folder, gid, *, seed=0, size=100, crs="EPSG:32636", resolution=30.0, skip=(), edit=None
) -> Path:
    """Write one clean granule. edit(layers) may change the arrays before writing."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    shape = (size, size)
    layers = {band: rng.integers(300, 4000, shape, dtype=np.int16) for band in BANDS}
    layers["Fmask"] = np.zeros(shape, np.uint8)
    layers |= {angle: np.full(shape, 3000, np.uint16) for angle in ANGLES}
    if edit:
        edit(layers)
    transform = from_origin(600000, 3500040, resolution, resolution)
    for name, data in layers.items():
        if name in skip:
            continue
        with rasterio.open(
            folder / f"{gid}.{name}.tif", "w", driver="GTiff", dtype=data.dtype, count=1,
            height=size, width=size, crs=crs, transform=transform, compress="deflate",
            nodata=-9999 if name in BANDS else None,
        ) as dst:  # fmt: skip
            dst.write(data, 1)
    return folder


def write_sample_batch(folder) -> None:
    """Six granules that show each verdict."""

    def cloudy(share):
        def edit(layers):
            layers["Fmask"][: int(share * 100)] = 1 << 1

        return edit

    def gap(layers):
        for band in BANDS:
            layers[band][:, :40] = -9999
        layers["Fmask"][:, :40] = 255

    write_granule(folder, granule_id(1), seed=1)
    write_granule(folder, granule_id(4), seed=2, edit=cloudy(0.35))
    write_granule(folder, granule_id(7), seed=3, edit=cloudy(0.80))
    write_granule(folder, granule_id(10), seed=4, edit=gap)
    write_granule(folder, granule_id(13), seed=5, crs="EPSG:32637")
    write_granule(folder, granule_id(16), seed=6, skip=("B04",))
