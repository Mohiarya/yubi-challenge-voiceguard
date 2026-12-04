"""FastAPI application: thin HTTP layer over the repository."""

from __future__ import annotations

import hmac
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, ValidationError

from voiceguard import ENGINE_VERSION, reports
from voiceguard.config import Settings
from voiceguard.detection import ml
from voiceguard.errors import PayloadTooLargeError, VoiceGuardError
from voiceguard.ingest import parse_upload
from voiceguard.models import Category, Severity, StoredEvaluation, Transcript
from voiceguard.storage.database import build_engine
from voiceguard.storage.repository import Repository

log = logging.getLogger("voiceguard.api")
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class BulkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversations: list[Any]  # validated one at a time so a bad item cannot sink the batch


def _validation_details(errors) -> list[dict]:
    # Never echo submitted values back: they may contain personal data.
    return [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in errors][:20]


def _process(repo: Repository, items: list[Any], settings: Settings) -> dict:
    if len(items) > settings.max_bulk_items:
        raise PayloadTooLargeError(f"at most {settings.max_bulk_items} conversations per request")
    results = []
    for position, item in enumerate(items):
        entry: dict[str, Any] = {"index": position, "conversation_id": None}
        try:
            transcript = Transcript.model_validate(item)
            entry["conversation_id"] = transcript.conversation_id
            stored = repo.submit(transcript)
            entry.update(status="duplicate" if stored.duplicate else "evaluated",
                         risk_score=stored.risk_score, severity=stored.severity.value,
                         matched_conversation_id=stored.conversation_id)
        except ValidationError as exc:
            entry.update(status="invalid", errors=_validation_details(exc.errors()))
        except VoiceGuardError as exc:
            entry.update(status=exc.code, errors=[{"field": "", "message": str(exc)}])
        except Exception:  # one failing item must not abort the rest
            log.exception("bulk item %s failed", position)
            entry.update(status="error", errors=[{"field": "", "message": "internal error"}])
        results.append(entry)
    counts: dict[str, int] = {}
    for entry in results:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    return {"total": len(results), "counts": counts, "results": results}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = build_engine(settings.database_url)
        app.state.repo = Repository(engine, settings.hash_secret)
        ml.warm_up()
        log.info("started engine_version=%s backend=%s auth=%s", ENGINE_VERSION, engine.dialect.name,
                 "on" if settings.api_key else "off")
        yield
        engine.dispose()

    app = FastAPI(title="VoiceGuard", version=ENGINE_VERSION, lifespan=lifespan,
                  description="Safety and invariant verification for voice-agent transcripts.")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        length = request.headers.get("content-length")
        if "chunked" in request.headers.get("transfer-encoding", "").lower():
            # Without a declared length the size cap cannot be enforced before buffering.
            return JSONResponse({"error": "length_required", "message": "Content-Length is required"}, 411)
        if length and length.isdigit() and int(length) > settings.max_upload_bytes:
            return JSONResponse({"error": "payload_too_large", "message": "request body too large"}, 413)
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error request_id=%s path=%s", request_id, request.url.path)
            response = JSONResponse({"error": "internal_error", "request_id": request_id}, 500)
        response.headers["X-Request-ID"] = request_id
        log.info("request_id=%s %s %s -> %s %.1fms", request_id, request.method, request.url.path,
                 response.status_code, (time.perf_counter() - started) * 1000)
        return response

    @app.exception_handler(VoiceGuardError)
    async def domain_error(_request: Request, exc: VoiceGuardError):
        return JSONResponse({"error": exc.code, "message": str(exc)}, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        return JSONResponse({"error": "validation_error", "details": _validation_details(exc.errors())}, 422)

    def require_key(key: str | None = Depends(_api_key_header)) -> None:
        if settings.api_key and not hmac.compare_digest((key or "").encode(), settings.api_key.encode()):
            raise HTTPException(401, "missing or invalid API key")

    def repo(request: Request) -> Repository:
        return request.app.state.repo

    @app.get("/health")
    def health(repository: Repository = Depends(repo)):
        repository.ping()
        return {"status": "ok", "engine_version": ENGINE_VERSION}

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(require_key)])

    @api.post("/evaluations", response_model=StoredEvaluation, status_code=201)
    def evaluate_one(transcript: Transcript, response: Response, repository: Repository = Depends(repo)):
        stored = repository.submit(transcript)
        if stored.duplicate:
            response.status_code = 200
        return stored

    @api.post("/evaluations/bulk")
    def evaluate_bulk(body: BulkRequest, repository: Repository = Depends(repo)):
        return _process(repository, body.conversations, settings)

    @api.post("/uploads")
    def upload(file: UploadFile = File(...), repository: Repository = Depends(repo)):
        data = file.file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise PayloadTooLargeError("file too large")
        return _process(repository, parse_upload(file.filename or "", data), settings)

    @api.get("/conversations")
    def conversations(severity: Severity | None = None, category: Category | None = None,
                      limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                      repository: Repository = Depends(repo)):
        total, items = repository.list(severity=severity and severity.value,
                                       category=category and category.value, limit=limit, offset=offset)
        return {"total": total, "items": items}

    @api.get("/conversations/{conversation_id}")
    def conversation(conversation_id: str, repository: Repository = Depends(repo)):
        return repository.get(conversation_id)

    @api.post("/conversations/{conversation_id}/reevaluate", response_model=StoredEvaluation)
    def reevaluate(conversation_id: str, repository: Repository = Depends(repo)):
        return repository.reevaluate(conversation_id)

    @api.get("/stats")
    def stats(repository: Repository = Depends(repo)):
        return repository.stats()

    @api.get("/reports/{fmt}")
    def report(fmt: str, severity: Severity | None = None, limit: int = Query(5000, ge=1, le=20000),
               repository: Repository = Depends(repo)):
        renderers = {"json": (reports.to_json, "application/json"), "csv": (reports.to_csv, "text/csv")}
        if fmt not in renderers:
            raise VoiceGuardError("format must be 'json' or 'csv'")
        render, media = renderers[fmt]
        rows = repository.report_rows(severity=severity and severity.value, limit=limit)
        return Response(render(rows), media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="voiceguard_report.{fmt}"'})

    @api.get("/logs")
    def logs(limit: int = Query(100, ge=1, le=1000), repository: Repository = Depends(repo)):
        return {"items": repository.logs(limit)}

    app.include_router(api)
    return app
