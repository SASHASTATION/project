import uuid

from psycopg.types.json import Jsonb

from app.config import INFERENCE_QUEUE, TRAINING_QUEUE
from app.db import active_model, connect
from app.logging_config import get_logger
from app.model import cache, save_artifact, train

log = get_logger("service")


class IdempotencyConflict(ValueError):
    pass


def enqueue_ticket(db, text, key=None, source="manual", true_label=None):
    ticket_id = uuid.uuid4()
    key = key or str(ticket_id)
    inserted = db.execute("""INSERT INTO tickets(id,idempotency_key,text,source,true_label)
       VALUES (%s,%s,%s,%s,%s) ON CONFLICT(idempotency_key) DO NOTHING RETURNING *""",
                          (ticket_id, key, text, source, true_label)).fetchone()
    if not inserted:
        existing = db.execute("SELECT * FROM tickets WHERE idempotency_key=%s", (key,)).fetchone()
        if existing["text"] != text or existing["source"] != source:
            raise IdempotencyConflict("Этот ключ уже использован для другого обращения")
        return existing
    db.execute("INSERT INTO outbox(aggregate_id,queue) VALUES (%s,%s)", (ticket_id, INFERENCE_QUEUE))
    log.info("ticket_queued id=%s source=%s", ticket_id, source)
    return inserted


def process_ticket(ticket_id):
    with connect() as db:
        row = db.execute("SELECT * FROM tickets WHERE id=%s FOR UPDATE", (ticket_id,)).fetchone()
        if not row or row["status"] != "queued":
            return row
        prediction = cache.predict(row["text"], active_model(db))
        result = db.execute("""UPDATE tickets SET status='done', completed_at=clock_timestamp(),
            label=%s,confidence=%s,needs_review=%s,scores=%s,inference_ms=%s,model_version=%s
            WHERE id=%s RETURNING *""",
            (prediction["label"], prediction["confidence"], prediction["needs_review"],
             Jsonb(prediction["scores"]), prediction["inference_ms"], prediction["model_version"], ticket_id)).fetchone()
        log.info("prediction_completed id=%s label=%s model=%s review=%s", ticket_id,
                 prediction["label"], prediction["model_version"], prediction["needs_review"])
        return result


def enqueue_training(db):
    job_id = uuid.uuid4()
    db.execute("INSERT INTO training_jobs(id) VALUES (%s)", (job_id,))
    db.execute("INSERT INTO outbox(aggregate_id,queue) VALUES (%s,%s)", (job_id, TRAINING_QUEUE))
    return {"id": job_id, "status": "queued"}


def train_and_register(job_id=None):
    # Session-level advisory lock survives commits, is released on process death.
    with connect() as db:
        db.execute("SELECT pg_advisory_lock(81022)")
        db.commit()
        try:
            if job_id:
                row = db.execute("SELECT * FROM training_jobs WHERE id=%s", (job_id,)).fetchone()
                if not row or row["status"] in ("done", "failed", "rejected"):
                    return
                db.execute("UPDATE training_jobs SET status='running' WHERE id=%s", (job_id,))
                db.commit()
            feedback = db.execute("""SELECT text, true_label AS label FROM tickets
                 WHERE source='manual' AND status='done' AND true_label IS NOT NULL
                 ORDER BY feedback_at, id""").fetchall()
            model, metrics = train(feedback)
            # Warm-up happens before any registry change. Training does not hold inference row locks.
            model.predict(["Где моя посылка"])
            version, path, sha256 = save_artifact(model)
            current = db.execute("SELECT metrics FROM model_versions WHERE active").fetchone()
            acceptable = metrics["quality_gate"] and (not current or
                metrics["macro_f1"] >= current["metrics"]["macro_f1"] - 0.02)
            metrics["promotion_accepted"] = acceptable
            if acceptable:
                db.execute("UPDATE model_versions SET active=false WHERE active")
            db.execute("""INSERT INTO model_versions(version,artifact_path,sha256,metrics,active)
                       VALUES (%s,%s,%s,%s,%s)""", (version, path, sha256, Jsonb(metrics), acceptable))
            if job_id:
                db.execute("""UPDATE training_jobs SET status=%s,model_version=%s,finished_at=now()
                           WHERE id=%s""", ("done" if acceptable else "rejected", version, job_id))
            db.commit()
            log.info("model_registered version=%s promoted=%s macro_f1=%.4f feedback=%s",
                     version, acceptable, metrics["macro_f1"], metrics["feedback_used"])
            return {"version": version, "metrics": metrics, "active": acceptable}
        finally:
            db.rollback()
            db.execute("SELECT pg_advisory_unlock(81022)")


def activate_version(version):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(81022)")
        row = db.execute("SELECT * FROM model_versions WHERE version=%s", (version,)).fetchone()
        if not row:
            raise KeyError(version)
        if not row["metrics"].get("quality_gate"):
            raise ValueError("Модель не прошла порог macro-F1")
        cache.load(row["version"], row["artifact_path"], row["sha256"])
        db.execute("UPDATE model_versions SET active=false WHERE active")
        db.execute("UPDATE model_versions SET active=true WHERE version=%s", (version,))
        log.info("model_activated version=%s", version)
    return {"version": version, "active": True}
