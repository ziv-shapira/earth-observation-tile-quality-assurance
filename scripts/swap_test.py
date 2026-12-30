"""Swap every pair of bands of a real tile in turn and see what the band-order check (R13) says.

python scripts/swap_test.py data/real 2026296

The tile needs all its bands. The files are not changed.
"""

import sys
from itertools import combinations
from pathlib import Path

from eoqa.bands import check_band_order
from eoqa.granule import find_granules
from eoqa.policy import DEFAULT_POLICY, load_policy
from eoqa.rules import WARN, check_pixels


def main(folder: Path, day: str) -> None:
    policy = load_policy(DEFAULT_POLICY)
    tile = next(g for g in find_granules(folder)[0] if f".{day}T" in g.id)
    result = check_pixels(tile, policy)
    bands, limit = result.samples, policy.r13.warn_pct
    print(tile.id, "with", int(result.land.sum()), "sampled pixels of clear land")
    given = check_band_order(bands, result.land, limit)
    print(f"as downloaded  {given.status} {given.measured_pct}")
    caught = named = 0
    for first, second in combinations(bands, 2):
        swapped = {**bands, first: bands[second], second: bands[first]}
        check = check_band_order(swapped, result.land, limit)
        caught += check.status == WARN
        named += f"{first} and {second}" in check.detail
        print(f"{first} and {second}    {check.status} {check.measured_pct} {check.detail}")
    print(f"{caught} of 15 swaps caught, {named} with the right pair among those named")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
