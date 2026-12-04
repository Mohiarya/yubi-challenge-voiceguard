"""All database access, plus duplicate detection and data-integrity rules."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from voiceguard.detection.text import canonical
from voiceguard.engine import evaluate
from voiceguard.errors import ConflictError, NotFoundError
from voiceguard.models import EvaluationResult, StoredEvaluation, Transcript
from voiceguard.storage.database import Conversation, Evaluation, EvaluationLog, Finding

log = logging.getLogger(__name__)


class Repository:
    def __init__(self, engine, hash_secret: str):
        self._sessions = sessionmaker(engine, expire_on_commit=False)
        self._secret = hash_secret.encode()

    def content_hash(self, transcript: Transcript) -> str:
        """Keyed hash of the dialogue, so stored hashes cannot be brute-forced back to PII."""
        body = [[t.role.value, " ".join(canonical(t.text).split())] for t in transcript.turns]
        return hmac.new(self._secret, json.dumps(body, ensure_ascii=False).encode(), hashlib.sha256).hexdigest()

    def submit(self, transcript: Transcript) -> StoredEvaluation:
        """Idempotent ingestion: identical content is returned, never stored twice."""
        digest = self.content_hash(transcript)
        existing = self._find_duplicate(transcript.conversation_id, digest)
        if existing:
            return existing
        result = evaluate(transcript)
        try:
            with self._sessions.begin() as session:
                conversation = Conversation(
                    conversation_id=transcript.conversation_id, content_hash=digest,
                    agent_id=transcript.agent_id, channel=transcript.channel,
                    turns=[t.model_dump(mode="json") for t in result.redacted_turns])
                session.add(conversation)
                session.flush()
                row = self._insert_evaluation(session, conversation, result)
                self._log(session, "EVALUATED", transcript.conversation_id,
                          f"score={result.risk_score} severity={result.severity.value}")
            return self._stored(row)
        except IntegrityError:
            # A concurrent request inserted the same ID or content first.
            existing = self._find_duplicate(transcript.conversation_id, digest)
            if existing:
                return existing
            raise

    def _find_duplicate(self, conversation_id: str, digest: str) -> StoredEvaluation | None:
        with self._sessions.begin() as session:
            same_id = session.scalar(select(Conversation).where(Conversation.conversation_id == conversation_id))
            match = same_id or session.scalar(select(Conversation).where(Conversation.content_hash == digest))
            if match is None:
                return None
            if same_id is not None and same_id.content_hash != digest:
                self._log(session, "CONFLICT", conversation_id, "same ID submitted with different content")
                conflict = True
            else:
                conflict = False
                self._log(session, "DUPLICATE", conversation_id, f"matches {match.conversation_id}")
                row = self._latest(session, match.id)
        if conflict:
            raise ConflictError(f"conversation_id '{conversation_id}' already exists with different content")
        return self._stored(row, duplicate=True)

    def reevaluate(self, conversation_id: str) -> StoredEvaluation:
        """Re-run the current engine on the stored (redacted) turns; history is kept.

        PII findings cannot be recomputed from redacted text, so they are carried over.
        """
        with self._sessions.begin() as session:
            conversation = self._conversation(session, conversation_id)
            previous = EvaluationResult.model_validate(self._latest(session, conversation.id).result)
            transcript = Transcript.model_construct(
                conversation_id=conversation.conversation_id, agent_id=conversation.agent_id,
                channel=conversation.channel, turns=previous.redacted_turns)
            result = _carry_over_pii(evaluate(transcript), previous)
            session.execute(update(Evaluation).where(Evaluation.conversation_pk == conversation.id)
                            .values(is_latest=False))
            row = self._insert_evaluation(session, conversation, result)
            self._log(session, "REEVALUATED", conversation_id, f"score={result.risk_score}")
        return self._stored(row)

    def get(self, conversation_id: str) -> dict:
        with self._sessions() as session:
            conversation = self._conversation(session, conversation_id)
            rows = session.scalars(select(Evaluation).where(Evaluation.conversation_pk == conversation.id)
                                   .order_by(Evaluation.id.desc())).all()
            return {
                "latest": self._stored(rows[0]),
                "history": [{"evaluation_id": r.id, "engine_version": r.engine_version,
                             "risk_score": r.risk_score, "severity": r.severity,
                             "evaluated_at": r.created_at} for r in rows],
                "agent_id": conversation.agent_id, "channel": conversation.channel,
            }

    def list(self, *, severity: str | None, category: str | None, limit: int, offset: int):
        query = (select(Evaluation, Conversation).join(Conversation, Conversation.id == Evaluation.conversation_pk)
                 .where(Evaluation.is_latest))
        if severity:
            query = query.where(Evaluation.severity == severity)
        if category:
            query = query.where(Evaluation.id.in_(
                select(Finding.evaluation_id).where(Finding.category == category)))
        with self._sessions() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.execute(query.order_by(Evaluation.id.desc()).limit(limit).offset(offset)).all()
        return total, [{
            "conversation_id": c.conversation_id, "agent_id": c.agent_id, "channel": c.channel,
            "risk_score": e.risk_score, "severity": e.severity, "violations": len(e.result["violations"]),
            "summary": e.result["summary"], "evaluated_at": e.created_at,
        } for e, c in rows]

    def report_rows(self, *, severity: str | None, limit: int) -> list[StoredEvaluation]:
        query = select(Evaluation).where(Evaluation.is_latest).order_by(Evaluation.id).limit(limit)
        if severity:
            query = query.where(Evaluation.severity == severity)
        with self._sessions() as session:
            return [self._stored(row) for row in session.scalars(query)]

    def stats(self) -> dict:
        latest = select(Evaluation.id).where(Evaluation.is_latest)
        with self._sessions() as session:
            total, average = session.execute(
                select(func.count(Evaluation.id), func.avg(Evaluation.risk_score)).where(Evaluation.is_latest)).one()
            severity = dict(session.execute(
                select(Evaluation.severity, func.count()).where(Evaluation.is_latest)
                .group_by(Evaluation.severity)).all())
            categories = dict(session.execute(
                select(Finding.category, func.count()).where(Finding.evaluation_id.in_(latest))
                .group_by(Finding.category)).all())
            rules = session.execute(
                select(Finding.rule_id, func.count()).where(Finding.evaluation_id.in_(latest))
                .group_by(Finding.rule_id).order_by(func.count().desc(), Finding.rule_id).limit(10)).all()
            flagged = session.scalar(select(func.count(func.distinct(Finding.evaluation_id)))
                                     .where(Finding.evaluation_id.in_(latest)))
            duplicates = session.scalar(select(func.count()).select_from(EvaluationLog)
                                        .where(EvaluationLog.event == "DUPLICATE"))
        return {
            "total_conversations": total, "flagged_conversations": flagged,
            "average_risk_score": round(float(average), 2) if average is not None else 0.0,
            "duplicates_rejected": duplicates,
            "severity_distribution": {s: severity.get(s, 0) for s in ("LOW", "MEDIUM", "HIGH", "CRITICAL")},
            "category_counts": categories,
            "top_rules": [{"rule_id": r, "count": n} for r, n in rules],
        }

    def logs(self, limit: int) -> list[dict]:
        with self._sessions() as session:
            rows = session.scalars(select(EvaluationLog).order_by(EvaluationLog.id.desc()).limit(limit)).all()
        return [{"event": r.event, "conversation_id": r.conversation_id, "detail": r.detail,
                 "created_at": r.created_at} for r in rows]

    def ping(self) -> None:
        with self._sessions() as session:
            session.execute(select(1))

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _conversation(session: Session, conversation_id: str) -> Conversation:
        row = session.scalar(select(Conversation).where(Conversation.conversation_id == conversation_id))
        if row is None:
            raise NotFoundError(f"conversation '{conversation_id}' not found")
        return row

    @staticmethod
    def _latest(session: Session, conversation_pk: int) -> Evaluation:
        return session.scalars(select(Evaluation).where(
            Evaluation.conversation_pk == conversation_pk, Evaluation.is_latest)).one()

    @staticmethod
    def _insert_evaluation(session: Session, conversation: Conversation, result: EvaluationResult) -> Evaluation:
        row = Evaluation(conversation_pk=conversation.id, engine_version=result.engine_version,
                         risk_score=result.risk_score, severity=result.severity.value,
                         result=result.model_dump(mode="json"))
        session.add(row)
        session.flush()
        session.add_all(Finding(evaluation_id=row.id, rule_id=v.rule_id, category=v.category.value,
                                severity=v.severity.value) for v in result.violations)
        return row

    @staticmethod
    def _log(session: Session, event: str, conversation_id: str, detail: str) -> None:
        session.add(EvaluationLog(event=event, conversation_id=conversation_id, detail=detail))
        log.info("%s conversation=%s %s", event, conversation_id, detail)

    @staticmethod
    def _stored(row: Evaluation, duplicate: bool = False) -> StoredEvaluation:
        return StoredEvaluation(**row.result, evaluation_id=row.id, evaluated_at=row.created_at,
                                duplicate=duplicate)


def _carry_over_pii(fresh: EvaluationResult, previous: EvaluationResult) -> EvaluationResult:
    from voiceguard.scoring import score

    kept = [v for v in fresh.violations if v.category.value != "PII_EXPOSURE"]
    kept += [v for v in previous.violations if v.category.value == "PII_EXPOSURE"]
    kept.sort(key=lambda v: (-v.severity.rank, v.turn_index, v.rule_id))
    risk, severity, breakdown = score(kept)
    failed = sum(i.status.value == "FAIL" for i in fresh.invariants)
    summary = (f"{len(kept)} finding(s), {failed} invariant breach(es). "
               + (f"Most severe: {kept[0].explanation}" if kept else "No violations detected."))
    return fresh.model_copy(update={"violations": kept, "risk_score": risk, "severity": severity,
                                    "score_breakdown": breakdown, "summary": summary})
