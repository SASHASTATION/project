import time

from app.broker import connection, publish, topology
from app.db import connect, heartbeat
from app.logging_config import get_logger

log = get_logger("dispatcher")


def dispatch_once(channel):
    with connect() as db:
        events = db.execute("""SELECT * FROM outbox WHERE published_at IS NULL
                   ORDER BY id LIMIT 20 FOR UPDATE SKIP LOCKED""").fetchall()
        for event in events:
            # Publishing then COMMIT can duplicate on a crash. Consumers are idempotent.
            publish(channel, event)
            db.execute("UPDATE outbox SET published_at=now(),attempts=attempts+1 WHERE id=%s", (event["id"],))
        heartbeat(db, "dispatcher")
    return len(events)


def main():
    while True:
        try:
            with connection() as conn:
                channel = conn.channel()
                topology(channel)
                channel.confirm_delivery()
                log.info("broker_connected")
                while True:
                    count = dispatch_once(channel)
                    conn.process_data_events(time_limit=0.1)
                    if not count:
                        time.sleep(0.5)
        except Exception:
            log.exception("dispatch_retry")
            time.sleep(3)


if __name__ == "__main__":
    main()
