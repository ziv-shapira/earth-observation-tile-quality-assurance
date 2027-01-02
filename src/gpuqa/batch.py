"""Check every image in a folder and write records, masks, the summary and the report."""

from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from imageqa.checks import FAIL, PASS, WARN, decide, reasons_for
from imageqa.files import BatchError, check_folders, sha256, write_json

from . import RULES_VERSION
from .images import Image, find_images, write_mask
from .policy import Policy
from .report import write_report
from .rules import MASK_BITS, check_image


def _file(image: Image | None, root: Path) -> dict | None:
    if image is None:
        return None
    try:
        digest = sha256(image.path)
    except OSError:
        digest = None
    return {
        "file": image.path.relative_to(root).as_posix(),
        "driver": image.driver,
        "sha256": digest,
    }


def run_batch(source: Path, references: Path, out: Path, policy: Policy) -> dict:
    """Compare every image under source with the correct images. Returns the summary."""
    source, references, out = Path(source), Path(references), Path(out)
    check_folders(source, out)
    if not references.is_dir():
        raise BatchError(f"folder of correct images not found: {references}")
    inner, outer = source.resolve(), references.resolve()
    if inner.is_relative_to(outer) or outer.is_relative_to(inner):
        raise BatchError("the images and the correct images must be in separate folders")
    images, unrecognised = find_images(source, cards=True)
    if not images:
        raise BatchError(f"no images found in {source}; expected model/driver/scene.png")
    correct, misplaced = find_images(references, cards=False)
    if not correct:
        raise BatchError(
            f"no correct images found in {references}; expected model/driver/scene.png"
        )
    by_scene = defaultdict(list)
    for reference in correct:
        by_scene[reference.model, reference.scene].append(reference)

    (out / "records").mkdir(parents=True, exist_ok=True)
    run_at = datetime.now(UTC).isoformat(timespec="seconds")
    reported, listed, counts = [], [], Counter({PASS: 0, WARN: 0, FAIL: 0})
    for image in images:
        result = check_image(image, by_scene[image.model, image.scene], policy)
        status = decide(result.checks, policy.required_rules)
        counts[status] += 1
        mask = None
        if result.mask is not None:
            mask = f"masks/{image.id}.png"
            write_mask(out / mask, result.mask)
        record = {
            "image_id": image.id,
            "model": image.model,
            "driver": image.driver,
            "card": image.card,
            "scene": image.scene,
            "status": status,
            "reasons": reasons_for(status, result.checks, policy.required_rules),
            "checks": [
                {k: v for k, v in asdict(c).items() if v is not None} for c in result.checks
            ],
            "mask": mask,
            "mask_bits": MASK_BITS if mask else None,
            "provenance": {
                "input": _file(image, source),
                "correct_image": _file(result.reference, references),
                "mask_sha256": sha256(out / mask) if mask else None,
                "policy_version": policy.version,
                "policy_sha256": policy.sha256,
                "rules_version": RULES_VERSION,
                "run_at": run_at,
            },
            "review": None,
        }
        path = out / "records" / f"{image.id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, record)
        reported.append((record, image, result.reference))
        listed.append({
            "image_id": image.id,
            "status": status,
            "reasons": record["reasons"],
            "record": f"records/{image.id}.json",
        })  # fmt: skip
    summary = {
        "run_at": run_at,
        "policy_version": policy.version,
        "rules_version": RULES_VERSION,
        "counts": dict(counts),
        "unrecognised_files": [p.relative_to(source).as_posix() for p in unrecognised],
        "unrecognised_correct_files": [p.relative_to(references).as_posix() for p in misplaced],
        "images": listed,
    }
    write_json(out / "summary.json", summary)
    write_report(out, reported, summary)
    return summary
