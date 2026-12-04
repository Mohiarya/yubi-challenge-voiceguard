"""JSON and CSV report rendering."""

from __future__ import annotations

import csv
import io
import json

from voiceguard.models import StoredEvaluation

COLUMNS = ["conversation_id", "risk_score", "conversation_severity", "evaluated_at", "engine_version",
           "rule_id", "category", "finding_severity", "turn_index", "role", "explanation",
           "remediation", "evidence"]


def to_json(rows: list[StoredEvaluation]) -> str:
    return json.dumps({"count": len(rows), "evaluations": [r.model_dump(mode="json") for r in rows]}, indent=2)


def _safe_cell(value: object) -> object:
    """Neutralise spreadsheet formula injection from attacker-controlled transcript text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def to_csv(rows: list[StoredEvaluation]) -> str:
    """One row per finding; clean conversations still get one row."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    for r in rows:
        head = [r.conversation_id, r.risk_score, r.severity.value, r.evaluated_at.isoformat(), r.engine_version]
        findings = [[v.rule_id, v.category.value, v.severity.value, v.turn_index, v.role.value,
                     v.explanation, v.remediation, v.evidence] for v in r.violations] or [[""] * 8]
        for finding in findings:
            writer.writerow([_safe_cell(c) for c in head + finding])
    return buffer.getvalue()
