"""Command line. Exit codes: 0 no tile failed, 1 at least one failed, 2 could not run."""

import argparse
import sys
from pathlib import Path

from .batch import BatchError, run_batch
from .policy import PolicyError, load_policy
from .synth import write_sample_batch, write_simulated_tiles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eoqa", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check every HLS granule in a folder")
    check.add_argument("source", type=Path)
    check.add_argument("--policy", type=Path, required=True)
    check.add_argument("--out", type=Path, required=True, help="new or empty folder")
    check.add_argument("--baseline", type=Path, help="folder of tiles from earlier years, for R9")
    sample = commands.add_parser("sample", help="write a small synthetic batch")
    sample.add_argument("folder", type=Path)
    simulate = commands.add_parser("simulate", help="write two full-size simulated tiles")
    simulate.add_argument("folder", type=Path)
    args = parser.parse_args(argv)

    if args.command == "sample":
        write_sample_batch(args.folder)
        print(f"Wrote 6 synthetic granules to {args.folder}")
        return 0
    if args.command == "simulate":
        write_simulated_tiles(args.folder)
        print(f"Wrote one simulated S30 tile and one simulated L30 tile to {args.folder}")
        return 0

    try:
        result = run_batch(args.source, args.out, load_policy(args.policy), args.baseline)
    except (PolicyError, BatchError) as exc:
        print(f"eoqa: {exc}", file=sys.stderr)
        return 2
    for feature in result["features"]:
        tile = feature["properties"]
        why = ", ".join(tile["reasons"])
        print(f"{tile['status']:4}  {tile['score']:5.1f}  {tile['granule_id']}  {why}".rstrip())
    counts = result["summary"]["counts"]
    print(", ".join(f"{count} {status}" for status, count in counts.items()))
    print(f"Report: {args.out / 'report.html'}")
    if skipped := result["summary"]["unrecognised_files"]:
        print(f"eoqa: {len(skipped)} .tif files ignored, not HLS names", file=sys.stderr)
    return 1 if counts["FAIL"] else 0
