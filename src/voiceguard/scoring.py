"""Explainable risk scoring.

score = 100 * (1 - product(1 - w_i)), where w_i is the severity weight, halved for each
repeat of the same rule. This guarantees: 0 <= score <= 100, adding a finding never lowers
the score, order does not matter, and one finding lands in its own severity band.
"""

from __future__ import annotations

from collections import Counter

from voiceguard.models import ScoreContribution, Severity, Violation

WEIGHTS = {Severity.LOW: 0.10, Severity.MEDIUM: 0.30, Severity.HIGH: 0.55, Severity.CRITICAL: 0.80}
BANDS = ((75.0, Severity.CRITICAL), (50.0, Severity.HIGH), (25.0, Severity.MEDIUM), (0.0, Severity.LOW))


def band(score: float) -> Severity:
    return next(severity for floor, severity in BANDS if score >= floor)


def score(violations: list[Violation]) -> tuple[float, Severity, list[ScoreContribution]]:
    ordered = sorted(violations, key=lambda v: (-v.severity.rank, v.rule_id, v.turn_index))
    seen: Counter[str] = Counter()
    remaining, previous, breakdown = 1.0, 0.0, []
    for violation in ordered:
        weight = WEIGHTS[violation.severity] * 0.5 ** seen[violation.rule_id]
        seen[violation.rule_id] += 1
        remaining *= 1.0 - weight
        current = round(100.0 * (1.0 - remaining), 2)
        breakdown.append(ScoreContribution(rule_id=violation.rule_id, turn_index=violation.turn_index,
                                           severity=violation.severity, points=round(current - previous, 2)))
        previous = current
    return previous, band(previous), breakdown
