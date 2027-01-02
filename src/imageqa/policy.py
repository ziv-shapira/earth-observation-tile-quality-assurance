"""Read and validate policy files. Each use case defines its own rules and limits."""

import hashlib
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


class PolicyError(ValueError):
    """The policy file is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class WarnLimit:
    warn_pct: float


def expect_keys(table, expected, where):
    if not isinstance(table, dict):
        raise PolicyError(f"{where} must be a table")
    missing, unknown = set(expected) - set(table), set(table) - set(expected)
    if missing:
        raise PolicyError(f"{where}: missing {', '.join(sorted(missing))}")
    if unknown:
        raise PolicyError(f"{where}: unknown {', '.join(sorted(unknown))}")


def number(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PolicyError(f"{where} must be a number")
    return value


def integer(value, where):
    if isinstance(value, bool) or not isinstance(value, int):
        raise PolicyError(f"{where} must be an integer")
    return value


def strings(value, where):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise PolicyError(f"{where} must be a list of strings")
    return tuple(value)


def warn_limit(table, where):
    expect_keys(table, [f.name for f in fields(WarnLimit)], where)
    limits = WarnLimit(warn_pct=float(number(table["warn_pct"], f"{where}.warn_pct")))
    if not 0 <= limits.warn_pct <= 100:
        raise PolicyError(f"{where}: need warn_pct from 0 to 100")
    return limits


def read_policy(path: Path, rules: tuple[str, ...], extra: list[str]) -> tuple[dict, str]:
    """The checked outline of a policy file, and its hash. extra names its own sections."""
    try:
        raw = Path(path).read_bytes()
        data = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"cannot read {path}: {exc}") from exc
    expect_keys(data, ["version", "required_rules", *extra, "rules"], "policy")
    if not isinstance(data["version"], str) or not data["version"]:
        raise PolicyError("version must be a non-empty string")
    required = strings(data["required_rules"], "required_rules")
    if unknown := set(required) - set(rules):
        raise PolicyError(f"required_rules: not available: {', '.join(sorted(unknown))}")
    return data, hashlib.sha256(raw).hexdigest()
