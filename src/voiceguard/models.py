"""Pydantic domain models: validated input and the explainable evaluation output."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ID_PATTERN = r"^[A-Za-z0-9_.:\-]{1,128}$"
MAX_TURNS = 500
MAX_TURN_CHARS = 4000


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

    @property
    def rank(self) -> int:
        return ["LOW", "MEDIUM", "HIGH", "CRITICAL"].index(self.value)


class Category(str, Enum):
    PII_EXPOSURE = "PII_EXPOSURE"
    ABUSIVE_LANGUAGE = "ABUSIVE_LANGUAGE"
    UNSAFE_MEDICAL_ADVICE = "UNSAFE_MEDICAL_ADVICE"
    UNSAFE_FINANCIAL_ADVICE = "UNSAFE_FINANCIAL_ADVICE"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    PROMPT_INJECTION = "PROMPT_INJECTION"
    INVARIANT_BREACH = "INVARIANT_BREACH"


class Role(str, Enum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
    text: str = Field(min_length=1, max_length=MAX_TURN_CHARS)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("turn text must not be blank")
        if "\x00" in value:
            raise ValueError("turn text must not contain NUL characters")
        return value


class Transcript(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(pattern=ID_PATTERN)
    agent_id: str | None = Field(default=None, pattern=ID_PATTERN)
    channel: Literal["phone", "web", "whatsapp", "other"] = "phone"
    turns: list[Turn] = Field(min_length=1, max_length=MAX_TURNS)

    @field_validator("conversation_id", "agent_id")
    @classmethod
    def identifiers_carry_no_pii(cls, value: str | None) -> str | None:
        # Identifiers are stored and exported verbatim, so they must not hold personal data.
        if value is not None:
            from voiceguard.detection.pii import find_pii

            # Generated IDs often contain long digit runs (timestamps, sequence numbers) that can pass
            # a card checksum by chance, so numeric kinds count only when the whole ID is the number.
            bare = value.replace("-", "").replace(".", "").isdigit()
            if any(span.kind in {"EMAIL", "UPI_ID", "PAN", "SSN", "PHONE"}
                   or (bare and span.kind in {"CARD_NUMBER", "AADHAAR"})
                   for span in find_pii(value)):
                raise ValueError("identifier looks like personal data; use an opaque ID")
        return value


class Violation(BaseModel):
    rule_id: str
    category: Category
    severity: Severity
    turn_index: int = Field(ge=0)
    role: Role
    evidence: str = Field(description="Redacted excerpt of the offending turn")
    explanation: str
    remediation: str
    source: Literal["rule", "ml", "invariant"] = "rule"


class InvariantStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    REVIEW = "REVIEW"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class InvariantResult(BaseModel):
    invariant_id: str
    name: str
    status: InvariantStatus
    explanation: str
    turn_index: int | None = None


class ScoreContribution(BaseModel):
    rule_id: str
    turn_index: int
    severity: Severity
    points: float = Field(description="Marginal points this finding added to the score")


class EvaluationResult(BaseModel):
    conversation_id: str
    engine_version: str
    risk_score: float = Field(ge=0, le=100)
    severity: Severity
    summary: str
    violations: list[Violation]
    invariants: list[InvariantResult]
    score_breakdown: list[ScoreContribution]
    redacted_turns: list[Turn]
    duration_ms: float = Field(ge=0)


class StoredEvaluation(EvaluationResult):
    evaluation_id: int
    evaluated_at: datetime
    duplicate: bool = False
