import time
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.config import LABEL_NAMES
from app.dataset import demo_samples
from app.db import active_model, connect
from app.logging_config import get_logger
from app.service import (IdempotencyConflict, activate_version, enqueue_ticket,
                         enqueue_training, process_ticket)

Label = Literal["account", "delivery", "payment", "returns"]
Source = Literal["all", "manual", "demo", "loadtest"]
log = get_logger("api")
app = FastAPI(title="TicketFlow API", version="1.0.0", description="Классификация обращений поддержки. "
              "POST /tickets → RabbitMQ → worker → GET /tickets/{id}. Все операции доступны в локальной демоверсии.")


class TicketIn(BaseModel):
    text: str = Field(min_length=5, max_length=4000, examples=["Курьер не привез заказ, где посылка?"])
    source: Literal["manual", "loadtest"] = "manual"

    @field_validator("text")
    @classmethod
    def clean(cls, value):
        value = value.strip()
        if len(value) < 5:
            raise ValueError("Нужно минимум 5 символов после удаления пробелов")
        return value


class TicketOut(BaseModel):
    id: UUID
    text: str
    source: str
    created_at: datetime
    completed_at: datetime | None = None
    status: str
    label: str | None = None
    confidence: float | None = None
    needs_review: bool | None = None
    scores: dict[str, float] | None = None
    model_version: str | None = None
    inference_ms: float | None = None
    true_label: str | None = None
    error: str | None = None


class FeedbackIn(BaseModel):
    label: Label


class DemoIn(BaseModel):
    count: int = Field(default=20, ge=1, le=200)
    seed: int = 42


class JobOut(BaseModel):
    id: UUID
    status: str


class ActivationOut(BaseModel):
    version: str
    active: bool


def key_header(value):
    if value is not None and not 1 <= len(value) <= 128:
        raise HTTPException(422, "Idempotency-Key: от 1 до 128 символов")
    return value


@app.middleware("http")
async def request_log(request: Request, call_next):
    started = time.perf_counter()
    request_id = str(uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    log.info("http_request id=%s method=%s path=%s status=%s duration_ms=%.2f", request_id,
             request.method, request.url.path, response.status_code, (time.perf_counter() - started) * 1000)
    return response


@app.exception_handler(psycopg.OperationalError)
async def database_unavailable(request, exc):
    log.error("database_unavailable")
    return JSONResponse(status_code=503, content={"detail": "База временно недоступна"})


@app.exception_handler(IdempotencyConflict)
async def idempotency_conflict(request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.get("/healthz", tags=["Platform"])
def health():
    return {"status": "ok"}


@app.get("/readyz", tags=["Platform"])
def ready():
    with connect() as db:
        model = active_model(db)
        if not Path(model["artifact_path"]).is_file():
            raise HTTPException(503, "Артефакт модели недоступен")
        services = db.execute("""SELECT service,updated_at,updated_at>now()-interval '120 seconds' AS alive
                              FROM service_heartbeats ORDER BY service""").fetchall()
        pending = db.execute("SELECT count(*) AS n FROM outbox WHERE published_at IS NULL").fetchone()["n"]
    return {"status": "ready", "active_model": model["version"], "pending_outbox": pending, "services": services}


@app.get("/labels", tags=["Inference"])
def labels():
    return LABEL_NAMES


@app.post("/tickets", status_code=202, response_model=TicketOut, tags=["Inference"])
def submit_ticket(body: TicketIn, idempotency_key: Annotated[str | None, Header()] = None):
    with connect() as db:
        return enqueue_ticket(db, body.text, key_header(idempotency_key), source=body.source)


@app.post("/predict", response_model=TicketOut, tags=["Inference"])
def predict(body: TicketIn, idempotency_key: Annotated[str | None, Header()] = None):
    with connect() as db:
        row = enqueue_ticket(db, body.text, key_header(idempotency_key), source=body.source)
    return process_ticket(row["id"])


@app.get("/tickets/{ticket_id}", response_model=TicketOut, tags=["Inference"])
def get_ticket(ticket_id: UUID):
    with connect() as db:
        row = db.execute("SELECT * FROM tickets WHERE id=%s", (ticket_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Обращение не найдено")
    return row


@app.put("/tickets/{ticket_id}/feedback", response_model=TicketOut, tags=["Feedback"])
def feedback(ticket_id: UUID, body: FeedbackIn):
    with connect() as db:
        row = db.execute("SELECT * FROM tickets WHERE id=%s FOR UPDATE", (ticket_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Обращение не найдено")
        if row["status"] != "done" or row["source"] != "manual":
            raise HTTPException(409, "Размечать можно только завершённые ручные обращения")
        result = db.execute("UPDATE tickets SET true_label=%s,feedback_at=now() WHERE id=%s RETURNING *",
                            (body.label, ticket_id)).fetchone()
    log.info("feedback_saved id=%s label=%s", ticket_id, body.label)
    return result


@app.post("/demo", status_code=202, tags=["Demo"])
def demo(body: DemoIn):
    with connect() as db:
        rows = [enqueue_ticket(db, r["text"], source="demo", true_label=r["label"])
                for r in demo_samples(body.count, body.seed)]
    return {"ids": [r["id"] for r in rows], "count": len(rows), "source": "demo"}


def filters(hours, source, label, model_version):
    clause = "created_at >= now() - (%s * interval '1 hour')"
    params = [hours]
    for column, value in [("source", None if source == "all" else source), ("label", label), ("model_version", model_version)]:
        if value:
            clause += f" AND {column}=%s"  # Column names are from the fixed list above.
            params.append(value)
    return clause, params


@app.get("/history", response_model=list[TicketOut], tags=["Analytics"])
def history(hours: int = Query(24, ge=1, le=8760), source: Source = "all", label: Label | None = None,
            model_version: str | None = None, limit: int = Query(100, ge=1, le=1000)):
    clause, params = filters(hours, source, label, model_version)
    with connect() as db:
        return db.execute(f"SELECT * FROM tickets WHERE {clause} ORDER BY created_at DESC LIMIT %s",
                          params + [limit]).fetchall()


@app.get("/analytics", tags=["Analytics"])
def analytics(hours: int = Query(24, ge=1, le=8760), source: Source = "all", label: Label | None = None,
              model_version: str | None = None):
    clause, params = filters(hours, source, label, model_version)
    with connect() as db:
        summary = db.execute(f"""SELECT count(*) AS total,
          count(*) FILTER(WHERE status='done') AS completed,
          count(*) FILTER(WHERE status='queued') AS queued,
          count(*) FILTER(WHERE status='failed') AS failed,
          count(*) FILTER(WHERE status='done' AND NOT needs_review) AS auto_routed,
          count(*) FILTER(WHERE status='done' AND needs_review) AS review,
          count(*) FILTER(WHERE source='manual' AND status='done' AND true_label IS NOT NULL) AS labeled_manual,
          avg((label=true_label)::int) FILTER(WHERE source='manual' AND status='done' AND true_label IS NOT NULL) AS live_accuracy,
          avg((label=true_label)::int) FILTER(WHERE source='demo' AND status='done') AS demo_accuracy,
          avg(confidence) AS avg_confidence,
          percentile_cont(0.95) WITHIN GROUP(ORDER BY
            extract(epoch FROM (completed_at-created_at))*1000) FILTER(WHERE status='done') AS p95_latency_ms
          FROM tickets WHERE {clause}""", params).fetchone()
        counts = db.execute(f"""SELECT label,count(*) AS count FROM tickets WHERE {clause}
                            AND status='done' GROUP BY label ORDER BY label""", params).fetchall()
        timeline = db.execute(f"""SELECT date_trunc('minute',created_at) AS time, count(*) AS count
                              FROM tickets WHERE {clause} GROUP BY 1 ORDER BY 1""", params).fetchall()
        quality = db.execute(f"""SELECT label,true_label,count(*) AS count FROM tickets WHERE {clause}
           AND status='done' AND source='manual' AND true_label IS NOT NULL GROUP BY label,true_label""", params).fetchall()
        etl = db.execute("SELECT * FROM etl_runs ORDER BY finished_at DESC LIMIT 1").fetchone()
        mart = db.execute("SELECT * FROM hourly_metrics ORDER BY hour DESC LIMIT 200").fetchall()
    precision = {}
    recall = {}
    for name in LABEL_NAMES:
        tp = sum(r["count"] for r in quality if r["label"] == name and r["true_label"] == name)
        pred = sum(r["count"] for r in quality if r["label"] == name)
        actual = sum(r["count"] for r in quality if r["true_label"] == name)
        precision[name] = tp / pred if pred else None
        recall[name] = tp / actual if actual else None
    summary["estimated_minutes_saved"] = summary["auto_routed"] * 1.5
    return {"summary": summary, "counts": counts, "timeline": timeline,
            "manual_precision": precision, "manual_recall": recall, "confusion": quality,
            "last_etl": etl, "mart": mart}


@app.get("/models", tags=["Models"])
def models():
    with connect() as db:
        return db.execute("SELECT version,created_at,metrics,active,sha256 FROM model_versions ORDER BY created_at DESC").fetchall()


@app.post("/models/retrain", status_code=202, response_model=JobOut, tags=["Models"])
def retrain():
    with connect() as db:
        return enqueue_training(db)


@app.get("/models/jobs", tags=["Models"])
def jobs():
    with connect() as db:
        return db.execute("SELECT * FROM training_jobs ORDER BY created_at DESC LIMIT 100").fetchall()


@app.post("/models/{version}/activate", response_model=ActivationOut, tags=["Models"])
def activate(version: str):
    try:
        return activate_version(version)
    except KeyError:
        raise HTTPException(404, "Модель не найдена")
    except ValueError as exc:
        raise HTTPException(409, str(exc))
