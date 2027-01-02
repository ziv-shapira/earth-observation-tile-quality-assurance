"""Compare images drawn by graphics cards with correct ones.

Both folders hold PNG files as model/driver/scene.png. The images to check may also be grouped by
card, as model/driver/card/scene.png.

Exit codes of check: 0 no image failed, 1 at least one failed, 2 could not run.
"""

import argparse
import sys
from pathlib import Path

from imageqa.files import BatchError, unused_folder
from imageqa.policy import PolicyError

from .batch import run_batch
from .policy import DEFAULT_POLICY, load_policy
from .report import RULE_NAMES


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gpuqa", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command")
    check = commands.add_parser("check", help="check every image in a folder")
    check.add_argument("source", type=Path, help="folder with the images to check")
    check.add_argument(
        "--references", type=Path, required=True, help="folder with the correct images"
    )
    check.add_argument("--policy", type=Path, default=DEFAULT_POLICY, help="file with the limits")
    check.add_argument("--out", type=Path, help="new or empty folder (default: out/<source name>)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command != "check":
        parser.print_help()
        return 2
    out = args.out or unused_folder(Path("out") / args.source.resolve().name)
    try:
        result = run_batch(args.source, args.references, out, load_policy(args.policy))
    except (PolicyError, BatchError) as exc:
        print(f"gpuqa: {exc}", file=sys.stderr)
        return 2
    for image in result["images"]:
        why = ", ".join(f"{RULE_NAMES[rule]} ({rule})" for rule in image["reasons"])
        print(f"{image['status']:4}  {image['image_id']}  {why}".rstrip())
    print(", ".join(f"{count} {status}" for status, count in result["counts"].items()))
    print(f"Report: {out / 'report.html'}")
    for key, what in (
        ("unrecognised_files", "files"),
        ("unrecognised_correct_files", "files among the correct images"),
    ):
        if skipped := result[key]:
            print(f"gpuqa: {len(skipped)} {what} ignored: wrong place or type", file=sys.stderr)
    return 1 if result["counts"]["FAIL"] else 0
