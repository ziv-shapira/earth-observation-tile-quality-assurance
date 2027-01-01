"""Run every rule over a batch and write records, masks, the summary and the report."""

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import rasterio
from rasterio.errors import RasterioError
from rasterio.transform import array_bounds
from rasterio.warp import transform_geom

from . import RULES_VERSION
from .bands import check_band_order
from .granule import Granule, find_granules
from .policy import Policy
from .report import write_report
from .rules import (
    FAIL,
    MASK_BITS,
    NOT_RUN,
    OTHER_RULES,
    PASS,
    PIXEL_RULES,
    WARN,
    Check,
    PixelResult,
    check_duplicates,
    check_files,
    check_grid,
    check_pixels,
    decide,
)
from .season import Baseline
from .shift import check_shift
from .strips import check_strips

SKIPPABLE = (*PIXEL_RULES, *OTHER_RULES)  # when an earlier rule fails


class BatchError(RuntimeError):
    """The batch cannot start."""


@dataclass
class _Tile:
    granule: Granule
    name: str
    checks: list[Check]
    grid: tuple | None
    score: float = 0.0
    content_sha256: str | None = None
    mask_sha256: str | None = None
    baseline: list[dict] = field(default_factory=list)


def _sha256(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _hash_inputs(granule: Granule) -> dict:
    hashes = {}
    for layer, path in sorted(granule.layers.items()):
        try:
            hashes[layer] = {"file": path.name, "sha256": _sha256(path)}
        except OSError as exc:
            hashes[layer] = {"file": path.name, "sha256": None, "error": str(exc)}
    return hashes


def _write_mask(path: Path, result: PixelResult, grid: tuple) -> str:
    crs, transform, (height, width) = grid
    profile = dict(driver="COG", dtype="uint8", count=1, height=height, width=width)
    with rasterio.open(
        path, "w", crs=crs, transform=transform, compress="deflate", overviews="none", **profile
    ) as dst:
        dst.write(result.mask, 1)
    return _sha256(path)


def _inspect(
    granule: Granule, name: str, policy: Policy, mask_dir: Path, baseline: Baseline | None
) -> _Tile:
    files, grids = check_files(granule, policy)
    grid = next(iter(grids.values()), None)
    skipped = [Check(r, NOT_RUN, "stopped by an earlier rule") for r in SKIPPABLE]
    if files.status == FAIL:
        return _Tile(granule, name, [files, Check("R2", NOT_RUN, "stopped by R1"), *skipped], grid)
    position = check_grid(granule, grids, policy)
    if position.status == FAIL:
        return _Tile(granule, name, [files, position, *skipped], grid)
    try:
        result = check_pixels(granule, policy)
        shift, season = (Check(rule, NOT_RUN, "no baseline was given") for rule in ("R8", "R9"))
        used = []
        order = check_band_order(result.samples, result.land, policy.r13.warn_pct)
        strip, in_strip = check_strips(result.lines, result.clear, policy.r14.warn_pct)
        result.mask |= (in_strip & result.clear).astype(np.uint8) << MASK_BITS["stripe"]
        if baseline:
            shift, used = check_shift(granule, baseline)
            season, unusual, in_season = baseline.check(granule, result.clear)
            used += [tile for tile in in_season if tile not in used]
            result.mask |= unusual.astype(np.uint8) << MASK_BITS["season"]
    except (RasterioError, OSError) as exc:
        files = Check("R1", FAIL, f"cannot read pixels: {exc}")
        return _Tile(granule, name, [files, position, *skipped], grid)
    mask_sha256 = _write_mask(mask_dir / f"{name}_reasons.tif", result, grid)
    return _Tile(
        granule, name, [files, position, *result.checks, shift, season, order, strip], grid,
        result.score, result.content_sha256, mask_sha256, used,
    )  # fmt: skip


def _footprint(grid: tuple | None) -> dict | None:
    if grid is None or grid[0] is None:
        return None
    crs, transform, (height, width) = grid
    west, south, east, north = array_bounds(height, width, transform)
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    try:
        return dict(transform_geom(crs, "EPSG:4326", {"type": "Polygon", "coordinates": [ring]}))
    except RasterioError:
        return None


def _write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def run_batch(source: Path, out: Path, policy: Policy, baseline: Path | None = None) -> dict:
    """Check every granule under source. Returns the batch summary.

    baseline is a folder of earlier tiles, for rules R8 and R9.
    """
    source, out = Path(source), Path(out)
    if not source.is_dir():
        raise BatchError(f"input folder not found: {source}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise BatchError(f"output must be a new or empty folder: {out}")
    granules, unrecognised = find_granules(source)
    if not granules:
        raise BatchError(f"no HLS granules found in {source}")
    earlier = None
    if baseline is not None:
        if not Path(baseline).is_dir():
            raise BatchError(f"baseline folder not found: {baseline}")
        earlier = Baseline(Path(baseline), policy)
        if not earlier.granules:
            raise BatchError(f"no usable HLS granules found in the baseline folder {baseline}")
    for name in ("records", "masks"):
        (out / name).mkdir(parents=True, exist_ok=True)

    run_at = datetime.now(UTC).isoformat(timespec="seconds")
    seen, tiles = Counter(), []
    for granule in granules:
        seen[granule.id] += 1
        copy = seen[granule.id]
        name = granule.id if copy == 1 else f"{granule.id}__{copy}"
        tiles.append(_inspect(granule, name, policy, out / "masks", earlier))

    duplicates = check_duplicates([(t.granule.id, t.content_sha256) for t in tiles])
    reported, features, counts = [], [], Counter({PASS: 0, WARN: 0, FAIL: 0})
    for tile, duplicate in zip(tiles, duplicates, strict=True):
        granule, checks = tile.granule, [*tile.checks, duplicate]
        status = decide(checks, policy.required_rules)
        counts[status] += 1
        reasons = [c.rule for c in checks if c.status in (WARN, FAIL)]
        if status != FAIL:  # after a failure, skipped rules are a consequence, not a reason
            reasons += [
                c.rule for c in checks if c.status == NOT_RUN and c.rule in policy.required_rules
            ]
        has_mask = tile.mask_sha256 is not None
        record = {
            "granule_id": granule.id,
            "tile_id": f"T{granule.tile}",
            "status": status,
            "score": tile.score,
            "reasons": reasons,
            "checks": [{k: v for k, v in asdict(c).items() if v is not None} for c in checks],
            "mask": f"masks/{tile.name}_reasons.tif" if has_mask else None,
            "mask_bits": MASK_BITS if has_mask else None,
            "provenance": {
                "source_folder": granule.folder.relative_to(source).as_posix(),
                "inputs": _hash_inputs(granule),
                "baseline": tile.baseline,
                "content_sha256": tile.content_sha256,
                "mask_sha256": tile.mask_sha256,
                "product_version": granule.version,
                "policy_version": policy.version,
                "policy_sha256": policy.sha256,
                "rules_version": RULES_VERSION,
                "model_version": None,
                "run_at": run_at,
            },
            "review": None,
        }
        _write_json(out / "records" / f"{tile.name}.json", record)
        reported.append((record, granule))
        features.append({
            "type": "Feature",
            "geometry": _footprint(tile.grid),
            "properties": {
                "granule_id": granule.id,
                "status": status,
                "score": tile.score,
                "reasons": reasons,
                "record": f"records/{tile.name}.json",
            },
        })  # fmt: skip
    summary = {
        "run_at": run_at,
        "policy_version": policy.version,
        "rules_version": RULES_VERSION,
        "counts": dict(counts),
        "unrecognised_files": [p.relative_to(source).as_posix() for p in unrecognised],
    }
    collection = {"type": "FeatureCollection", "summary": summary, "features": features}
    _write_json(out / "summary.geojson", collection)
    write_report(out, reported, summary, policy)
    return collection
