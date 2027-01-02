"""What a rule returns, and how the results of all rules become one verdict."""

from dataclasses import dataclass

PASS, WARN, FAIL, NOT_RUN = "PASS", "WARN", "FAIL", "NOT_RUN"
SEVERITY = {PASS: 0, WARN: 1, FAIL: 2}


@dataclass(frozen=True)
class Check:
    rule: str
    status: str
    detail: str
    measured_pct: float | None = None
    warn_pct: float | None = None
    fail_pct: float | None = None
    measured_px: float | None = None
    warn_px: float | None = None
    fail_px: float | None = None


def decide(checks: list[Check], required_rules: tuple[str, ...]) -> str:
    """The most severe result wins; a required rule that did not run is at least WARN."""
    status = max((c.status for c in checks if c.status != NOT_RUN), key=SEVERITY.get, default=WARN)
    skipped = any(c.status == NOT_RUN and c.rule in required_rules for c in checks)
    return WARN if status == PASS and skipped else status


def reasons_for(status: str, checks: list[Check], required_rules: tuple[str, ...]) -> list[str]:
    """The rules that explain the verdict."""
    reasons = [c.rule for c in checks if c.status in (WARN, FAIL)]
    if status != FAIL:  # after a failure, skipped rules are a consequence, not a reason
        reasons += [c.rule for c in checks if c.status == NOT_RUN and c.rule in required_rules]
    return reasons
