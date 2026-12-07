import os
import time
import uuid

from psycopg import sql

from app.broker import connection, topology
from app.config import INFERENCE_QUEUE, TRAINING_QUEUE
from app.db import connect, heartbeat
from app.logging_config import get_logger
from app.service import process_ticket, train_and_register

KIND = os.getenv("WORKER_KIND", "inference")
log = get_logger(KIND + "-worker")


def record_failure(item_id, kind):
    table = "tickets" if kind == "inference" else "training_jobs"
    with connect() as db:
        row = db.execute(sql.SQL("""UPDATE {} SET processing_attempts=processing_attempts+1,
          error='Processing failed; see service logs' WHERE id=%s RETURNING processing_attempts""").format(
              sql.Identifier(table)), (item_id,)).fetchone()
        if row and row["processing_attempts"] >= 3:
            db.execute(sql.SQL("UPDATE {} SET status='failed' WHERE id=%s").format(sql.Identifier(table)), (item_id,))
            return False
    return True


def main():
    queue = INFERENCE_QUEUE if KIND == "inference" else TRAINING_QUEUE
    while True:
        try:
            with connection() as conn:
                channel = conn.channel()
                topology(channel)
                channel.basic_qos(prefetch_count=1)
                log.info("consumer_ready queue=%s", queue)
                for method, properties, body in channel.consume(queue=queue, inactivity_timeout=5, auto_ack=False):
                    with connect() as db:
                        heartbeat(db, KIND + "-worker")
                    if method is None:
                        continue
                    try:
                        item_id = uuid.UUID(body.decode())
                    except (ValueError, UnicodeError):
                        log.error("invalid_message")
                        channel.basic_nack(method.delivery_tag, requeue=False)
                        continue
                    try:
                        if KIND == "inference":
                            process_ticket(item_id)
                        else:
                            train_and_register(item_id)
                        channel.basic_ack(method.delivery_tag)
                    except Exception:
                        log.exception("processing_error id=%s", item_id)
                        retry = record_failure(item_id, KIND)
                        channel.basic_nack(method.delivery_tag, requeue=retry)
                        if retry:
                            time.sleep(2)
        except Exception:
            log.exception("consumer_reconnect")
            time.sleep(3)


if __name__ == "__main__":
    main()
