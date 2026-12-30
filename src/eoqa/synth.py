"""Write synthetic HLS granules for demos and tests. Not real imagery."""

from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

BANDS = ("B02", "B03", "B04", "B8A", "B11", "B12")
L30_BANDS = ("B02", "B03", "B04", "B05", "B06", "B07")
ANGLES = ("SZA", "SAA", "VZA", "VAA")


# Real files can describe UTM by its parameters, without an EPSG code.
UTM_36N_WITHOUT_EPSG = (
    "+proj=tmerc +lat_0=0 +lon_0=33 +k=0.9996 +x_0=500000 +y_0=0 +ellps=WGS84 +units=m"
)


def granule_id(day: int = 1, tile: str = "36RXV", product: str = "S30") -> str:
    return f"HLS.{product}.T{tile}.2026{day:03d}T082331.v2.0"


def write_granule(
    folder, gid, *, seed=0, size=100, crs="EPSG:32636", resolution=30.0, skip=(), edit=None,
    bands=BANDS,
) -> Path:  # fmt: skip
    """Write one clean granule. edit(layers) may change the arrays before writing."""
    folder = Path(folder)
    rng = np.random.default_rng(seed)
    shape = (size, size)
    # Noise, put in the order of brightness that bare ground has.
    noise = np.sort(rng.integers(300, 4000, (len(bands), *shape), dtype=np.int16), axis=0)
    if len(bands) == 6:
        noise = noise[[0, 1, 2, 3, 5, 4]]
    layers = {band: data.copy() for band, data in zip(bands, noise, strict=True)}
    layers["Fmask"] = np.zeros(shape, np.uint8)
    layers |= {angle: np.full(shape, 3000, np.uint16) for angle in ANGLES}
    if edit:
        edit(layers)
    kept = {name: data for name, data in layers.items() if name not in skip}
    _write_layers(folder, gid, kept, bands, crs, resolution)
    return folder


def _write_layers(folder, gid, layers, bands, crs, resolution=30.0) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    transform = from_origin(600000, 3500040, resolution, resolution)
    for name, data in layers.items():
        with rasterio.open(
            folder / f"{gid}.{name}.tif", "w", driver="GTiff", dtype=data.dtype, count=1,
            height=data.shape[0], width=data.shape[1], crs=crs, transform=transform,
            compress="deflate", nodata=-9999 if name in bands else None,
        ) as dst:  # fmt: skip
            dst.write(data, 1)
            dst.update_tags(SIMULATED="YES")


def _smooth(rng, size, cells):
    """Random values from 0 to 1 that vary gently, with about this many cells across."""
    grid = rng.random((cells + 1, cells + 1), dtype=np.float32)
    at, knots = np.linspace(0, cells, size), np.arange(cells + 1)
    rows = np.stack([np.interp(at, knots, column) for column in grid.T], axis=1)
    return np.stack([np.interp(at, knots, row).astype(np.float32) for row in rows])


def _shift(mask, down, right):
    """Move a mask without wrapping around the edges."""
    size, moved = mask.shape[0], np.zeros_like(mask)
    moved[max(down, 0) : size + min(down, 0), max(right, 0) : size + min(right, 0)] = mask[
        max(-down, 0) : size + min(-down, 0), max(-right, 0) : size + min(-right, 0)
    ]
    return moved


def _scene(seed, size, bands, cloud_share, missing_share):
    """Farm fields under clouds with shadows, and an empty corner outside the satellite's path."""
    rng = np.random.default_rng(seed)
    field = max(size // 60, 1)
    count = -(-size // field)
    plots = rng.random((count, count), dtype=np.float32)
    green = np.kron(plots, np.ones((field, field), np.float32))[:size, :size]
    relief = _smooth(rng, size, 6)
    clouds = 0.7 * _smooth(rng, size, 9) + 0.3 * _smooth(rng, size, 40)
    cloud = clouds > np.quantile(clouds, 1 - cloud_share)
    offset = size // 90
    shadow = _shift(cloud, -offset, -offset) & ~cloud
    near = cloud | shadow
    for down, right in ((5, 0), (-5, 0), (0, 5), (0, -5)):  # 150 m, as in HLS
        near = near | _shift(cloud | shadow, down, right)
    column = np.linspace(0, 1, size, dtype=np.float32)[None, :]
    row = column.T
    edge = column + 0.25 * row
    missing = edge < np.quantile(edge, missing_share)

    # Bare soil and full crop, in reflectance: blue, green, red, near infrared, two shortwave.
    soil, crop = (0.09, 0.13, 0.18, 0.26, 0.34, 0.29), (0.03, 0.07, 0.04, 0.45, 0.20, 0.09)
    layers = {}
    for band, bare, planted in zip(bands, soil, crop, strict=True):
        value = bare + (planted - bare) * green
        value = value * (0.85 + 0.3 * relief) + 0.004 * rng.standard_normal(value.shape, np.float32)
        value = np.where(shadow, value * 0.45, value)
        value = np.where(cloud, 0.45 + 0.4 * clouds, value)
        layers[band] = np.where(missing, -9999, np.round(value * 10000)).astype(np.int16)
    aerosol = np.digitize(_smooth(rng, size, 4), (0.3, 0.6, 0.8)).astype(np.uint8)
    fmask = cloud * 2 | (near & ~cloud & ~shadow) * 4 | shadow * 8 | aerosol << 6
    layers["Fmask"] = np.where(missing, 255, fmask).astype(np.uint8)
    for angle, degrees in zip(ANGLES, (38, 155, 7, 105), strict=True):
        layers[angle] = np.where(missing, 0, degrees * 100 + column * 200).astype(np.uint16)
    return layers


def write_simulated_tiles(folder, size=3660) -> None:
    """One S30 and one L30 tile that look and behave like real downloads."""
    for product, bands, day, cloud_share, missing_share in (
        ("S30", BANDS, 1, 0.08, 0.01),
        ("L30", L30_BANDS, 2, 0.05, 0.14),
    ):
        layers = _scene(day, size, bands, cloud_share, missing_share)
        gid = granule_id(day, product=product)
        _write_layers(Path(folder), gid, layers, bands, UTM_36N_WITHOUT_EPSG)


def write_sample_batch(folder, size=480) -> None:
    """Six small granules that show each verdict."""
    for day, cloud_share, missing_share, crs, skip in (
        (1, 0.05, 0.01, UTM_36N_WITHOUT_EPSG, None),
        (4, 0.25, 0.01, UTM_36N_WITHOUT_EPSG, None),
        (7, 0.70, 0.01, UTM_36N_WITHOUT_EPSG, None),
        (10, 0.05, 0.40, UTM_36N_WITHOUT_EPSG, None),
        (13, 0.05, 0.01, "EPSG:32637", None),  # the tile ID says zone 36
        (16, 0.05, 0.01, UTM_36N_WITHOUT_EPSG, "B04"),
    ):
        layers = _scene(day, size, BANDS, cloud_share, missing_share)
        layers.pop(skip, None)
        _write_layers(Path(folder), granule_id(day), layers, BANDS, crs)
