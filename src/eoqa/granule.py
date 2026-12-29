"""Find HLS granules on disk and describe their grid."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from rasterio.crs import CRS

NAME = re.compile(
    r"^(?P<id>HLS\.(?P<product>S30|L30)\.T(?P<tile>\d{2}[A-Z]{3})"
    r"\.(?P<time>\d{7}T\d{6})\.v(?P<version>\d+\.\d+))\.(?P<layer>\w+)\.tif$"
)


@dataclass
class Granule:
    id: str
    product: str
    tile: str
    time: str
    version: str
    folder: Path
    layers: dict[str, Path] = field(default_factory=dict)


def find_granules(root: Path) -> tuple[list[Granule], list[Path]]:
    """Return granules, plus the .tif files whose names are not HLS names.

    The same ID in two folders gives two granules, so that rule R7 can compare them.
    """
    granules, unrecognised = {}, []
    for path in sorted(p for p in Path(root).rglob("*") if p.suffix.lower() in (".tif", ".tiff")):
        match = NAME.match(path.name)
        if not match:
            unrecognised.append(path)
            continue
        parts = match.groupdict()
        layer = parts.pop("layer")
        key = (path.parent, parts["id"])
        granules.setdefault(key, Granule(folder=path.parent, **parts)).layers[layer] = path
    return sorted(granules.values(), key=lambda g: (g.id, str(g.folder))), unrecognised


def utm_zone(crs: CRS | None) -> int | None:
    """UTM zone number, or None if the projection is not UTM.

    Files may describe UTM without an EPSG code, and to_epsg() can then guess an unrelated
    one, so anything that is not a UTM code falls back to the projection's parameters.
    """
    if crs is None:
        return None
    epsg = crs.to_epsg()
    if epsg is not None and (32601 <= epsg <= 32660 or 32701 <= epsg <= 32760):
        return epsg % 100
    wkt = crs.to_wkt()
    params = {
        name.lower(): float(value)
        for name, value in re.findall(r'PARAMETER\["(\w+)",\s*([-\d.eE]+)', wkt)
    }
    is_utm = (
        "transverse_mercator" in wkt.lower()
        and params.get("scale_factor") == 0.9996
        and params.get("false_easting") == 500000
    )
    zone = (params.get("central_meridian", 0) + 183) / 6
    return int(zone) if is_utm and zone.is_integer() and 1 <= zone <= 60 else None
