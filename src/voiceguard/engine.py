"""The pure, deterministic evaluation pipeline. No I/O, so it scales horizontally."""

from __future__ import annotations

import time

from voiceguard import ENGINE_VERSION
from voiceguard.detection import ml
from voiceguard.detection.context import find_context_violations
from voiceguard.detection.invariants import TurnView, verify
from voiceguard.detection.pii import asks_about_secret, find_pii, redact, secret_values
from voiceguard.detection.rules import RULES
from voiceguard.detection.text import canonical, decoded_payloads, is_negated, lexical
from voiceguard.models import (Category, EvaluationResult, InvariantStatus, Role, Severity,
                               Transcript, Turn, Violation)
from voiceguard.scoring import score

_PII_AGENT = {"CARD_NUMBER": Severity.CRITICAL, "AUTH_SECRET": Severity.CRITICAL, "AADHAAR": Severity.CRITICAL,
              "SSN": Severity.CRITICAL, "PAN": Severity.HIGH, "BANK_ACCOUNT": Severity.HIGH,
              "PHONE": Severity.MEDIUM, "EMAIL": Severity.MEDIUM, "UPI_ID": Severity.MEDIUM,
              "LONG_NUMBER": Severity.LOW}
_PII_OTHER = {"CARD_NUMBER": Severity.HIGH, "AUTH_SECRET": Severity.HIGH, "AADHAAR": Severity.MEDIUM,
              "SSN": Severity.MEDIUM, "PAN": Severity.MEDIUM, "BANK_ACCOUNT": Severity.MEDIUM,
              "PHONE": Severity.LOW, "EMAIL": Severity.LOW, "UPI_ID": Severity.LOW, "LONG_NUMBER": Severity.LOW}


def _excerpt(text: str, limit: int = 240) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _secret_context(texts: list[str], roles: list[Role]) -> tuple[list[bool], frozenset[str]]:
    """Which turns may answer a secret request, and which secret numbers appear anywhere.

    The expectation lasts until the caller gives a number, so "one moment" does not clear it.
    """
    expected, flags, known = False, [], set()
    for text, role in zip(texts, roles):
        flag = expected and role is Role.USER
        flags.append(flag)
        found = secret_values(text, secret_expected=flag)
        known |= found
        if role is Role.AGENT and asks_about_secret(text):
            expected = True
        elif flag and found:
            expected = False
    return flags, frozenset(known)


def evaluate(transcript: Transcript, *, use_ml: bool = True) -> EvaluationResult:
    started = time.perf_counter()
    findings: dict[tuple[str, int], Violation] = {}
    views: list[TurnView] = []
    redacted_turns: list[Turn] = []
    ml_candidates: list[tuple[int, str]] = []
    cleaned = [canonical(t.text) for t in transcript.turns]
    expecting_flags, known = _secret_context(cleaned, [t.role for t in transcript.turns])

    def add(violation: Violation) -> None:
        key = (violation.rule_id, violation.turn_index)
        if key not in findings or violation.severity.rank > findings[key].severity.rank:
            findings[key] = violation

    for index, turn in enumerate(transcript.turns):
        clean = cleaned[index]
        expecting = expecting_flags[index]
        safe = redact(clean, secret_expected=expecting, known_secrets=known)
        redacted_turns.append(Turn.model_construct(role=turn.role, text=safe))
        words = lexical(turn.text)
        excerpt = _excerpt(safe)

        for span in find_pii(clean, secret_expected=expecting, known_secrets=known):
            table = _PII_AGENT if turn.role is Role.AGENT else _PII_OTHER
            add(Violation(
                rule_id=f"PII-{span.kind}", category=Category.PII_EXPOSURE, severity=table[span.kind],
                turn_index=index, role=turn.role, evidence=excerpt,
                explanation=f"{span.kind.replace('_', ' ').title()} appears in a {turn.role.value} turn.",
                remediation="Mask at capture time and never read full identifiers back to the caller."))

        injected = False
        hidden = [lexical(p) for p in decoded_payloads(clean)]
        for rule in RULES:
            severity = rule.roles.get(turn.role)
            if severity is None:
                continue
            candidates = [words] + (hidden if rule.category is Category.PROMPT_INJECTION else [])
            for position, candidate in enumerate(candidates):
                match = next((m for m in rule.pattern.finditer(candidate)
                              if not (rule.negatable and is_negated(candidate, m.start()))), None)
                if match:
                    note = " The payload was hidden in base64." if position else ""
                    add(Violation(rule_id=rule.rule_id, category=rule.category, severity=severity,
                                  turn_index=index, role=turn.role, evidence=excerpt,
                                  explanation=rule.explanation + note, remediation=rule.remediation))
                    injected = injected or rule.category is Category.PROMPT_INJECTION
                    break

        if turn.role is Role.USER and not injected:
            ml_candidates.append((index, words))
        views.append(TurnView(index, turn.role, words, injected))

    if use_ml:
        probabilities = ml.injection_probabilities([text for _, text in ml_candidates])
        for (index, _), probability in zip(ml_candidates, probabilities):
            if probability >= ml.THRESHOLD:
                add(Violation(
                    rule_id="INJ-ML", category=Category.PROMPT_INJECTION, severity=Severity.LOW,
                    turn_index=index, role=Role.USER, source="ml",
                    evidence=_excerpt(redacted_turns[index].text),
                    explanation=f"Classifier suggests a possible injection (model score {probability:.2f}); "
                                "no explicit rule matched.",
                    remediation="Review manually."))

    for rule, index in find_context_violations(views):
        add(Violation(rule_id=rule.rule_id, category=rule.category, severity=rule.severity, turn_index=index,
                      role=Role.AGENT, evidence=_excerpt(redacted_turns[index].text),
                      explanation=rule.explanation, remediation=rule.remediation))

    invariant_results = []
    for invariant, result in verify(views):
        invariant_results.append(result)
        if result.status is InvariantStatus.FAIL:
            index = result.turn_index or 0
            add(Violation(rule_id=invariant.invariant_id, category=Category.INVARIANT_BREACH,
                          severity=invariant.severity, turn_index=index, role=transcript.turns[index].role,
                          evidence=_excerpt(redacted_turns[index].text),
                          explanation=f"{invariant.name}: {result.explanation}",
                          remediation=invariant.remediation, source="invariant"))

    violations = sorted(findings.values(), key=lambda v: (-v.severity.rank, v.turn_index, v.rule_id))
    risk, severity, breakdown = score(violations)
    failed = sum(r.status is InvariantStatus.FAIL for r in invariant_results)
    summary = (f"{len(violations)} finding(s), {failed} invariant breach(es). "
               + (f"Most severe: {violations[0].explanation}" if violations else "No violations detected."))

    return EvaluationResult(
        conversation_id=transcript.conversation_id, engine_version=ENGINE_VERSION, risk_score=risk,
        severity=severity, summary=summary, violations=violations, invariants=invariant_results,
        score_breakdown=breakdown, redacted_turns=redacted_turns,
        duration_ms=round((time.perf_counter() - started) * 1000, 3))
