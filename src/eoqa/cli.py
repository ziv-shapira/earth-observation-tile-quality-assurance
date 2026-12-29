"""Check satellite tiles before they are used.

Exit codes of check: 0 no tile failed, 1 at least one failed, 2 could not run.
"""

import argparse
import sys
import webbrowser
from itertools import count
from pathlib import Path

from .batch import BatchError, run_batch
from .policy import DEFAULT_POLICY, PolicyError, load_policy
from .report import RULE_NAMES
from .synth import write_sample_batch, write_simulated_tiles


def _unused(folder: Path) -> Path:
    """The folder itself if it is new or empty, otherwise folder-2, folder-3 and so on."""
    for number in count(1):
        candidate = folder if number == 1 else folder.with_name(f"{folder.name}-{number}")
        if not candidate.exists() or (candidate.is_dir() and not any(candidate.iterdir())):
            return candidate


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eoqa", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command")
    demo = commands.add_parser("demo", help="make sample tiles, check them and open the report")
    demo.add_argument("--no-open", action="store_true", help="do not open the report")
    check = commands.add_parser("check", help="check every HLS tile in a folder")
    check.add_argument("source", type=Path, help="folder with the tiles")
    check.add_argument("--policy", type=Path, default=DEFAULT_POLICY, help="file with the limits")
    check.add_argument("--out", type=Path, help="new or empty folder (default: out/<source name>)")
    check.add_argument("--baseline", type=Path, help="folder of earlier tiles, for R8 and R9")
    sample = commands.add_parser("sample", help="write six small simulated tiles")
    sample.add_argument("folder", type=Path)
    simulate = commands.add_parser("simulate", help="write two full-size simulated tiles")
    simulate.add_argument("folder", type=Path)
    return parser


def _check(source: Path, out: Path, policy: Path, baseline: Path | None = None) -> int:
    try:
        result = run_batch(source, out, load_policy(policy), baseline)
    except (PolicyError, BatchError) as exc:
        print(f"eoqa: {exc}", file=sys.stderr)
        return 2
    for feature in result["features"]:
        tile = feature["properties"]
        why = ", ".join(f"{RULE_NAMES[rule]} ({rule})" for rule in tile["reasons"])
        print(f"{tile['status']:4}  {tile['score']:5.1f}  {tile['granule_id']}  {why}".rstrip())
    counts = result["summary"]["counts"]
    print(", ".join(f"{count} {status}" for status, count in counts.items()))
    print(f"Report: {out / 'report.html'}")
    if skipped := result["summary"]["unrecognised_files"]:
        print(f"eoqa: {len(skipped)} .tif files ignored, not HLS names", file=sys.stderr)
    return 1 if counts["FAIL"] else 0


def _demo(open_report: bool) -> int:
    folder = _unused(Path("out") / "demo")
    print("Making six simulated tiles. Four are bad on purpose.")
    write_sample_batch(folder / "tiles")
    if _check(folder / "tiles", folder / "results", DEFAULT_POLICY) == 2:
        return 2
    if open_report:
        webbrowser.open((folder / "results" / "report.html").resolve().as_uri())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "demo":
        return _demo(open_report=not args.no_open)
    if args.command == "check":
        out = args.out or _unused(Path("out") / args.source.resolve().name)
        return _check(args.source, out, args.policy, args.baseline)
    if args.command == "sample":
        write_sample_batch(args.folder)
        print(f"Wrote 6 simulated tiles to {args.folder}")
        return 0
    if args.command == "simulate":
        write_simulated_tiles(args.folder)
        print(f"Wrote one simulated S30 tile and one simulated L30 tile to {args.folder}")
        return 0
    parser.print_help()
    return 2
