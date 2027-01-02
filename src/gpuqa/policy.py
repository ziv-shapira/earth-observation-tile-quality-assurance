"""Load and validate the policy file for graphics card images."""

from dataclasses import dataclass
from pathlib import Path

from imageqa.policy import PolicyError, expect_keys, integer, read_policy, warn_limit

DEFAULT_POLICY = Path(__file__).parent / "policies" / "default.toml"
RULES = ("G1", "G2")


@dataclass(frozen=True)
class CompareLimits:
    min_change: int  # levels out of 255
    warn_pct: float


@dataclass(frozen=True)
class Policy:
    version: str
    sha256: str
    required_rules: tuple[str, ...]
    same_driver: CompareLimits
    other_driver: CompareLimits


def _compare_limits(table, where):
    expect_keys(table, ["min_change", "warn_pct"], where)
    change = integer(table["min_change"], f"{where}.min_change")
    if not 0 <= change < 255:
        raise PolicyError(f"{where}: min_change must be from 0 to 254")
    return CompareLimits(change, warn_limit({"warn_pct": table["warn_pct"]}, where).warn_pct)


def load_policy(path: Path) -> Policy:
    data, sha256 = read_policy(path, RULES, [])
    expect_keys(data["rules"], ["G2"], "rules")
    compare = data["rules"]["G2"]
    expect_keys(compare, ["same_driver", "other_driver"], "rules.G2")
    return Policy(
        version=data["version"],
        sha256=sha256,
        required_rules=tuple(data["required_rules"]),
        same_driver=_compare_limits(compare["same_driver"], "rules.G2.same_driver"),
        other_driver=_compare_limits(compare["other_driver"], "rules.G2.other_driver"),
    )
