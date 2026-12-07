import time

from app.db import connect
from app.logging_config import get_logger

log = get_logger("etl")


def refresh_mart():
    started = time.perf_counter()
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(81023)")
        # A full rebuild also incorporates feedback arriving for old tickets. Atomic to readers.
        db.execute("DELETE FROM hourly_metrics")
        result = db.execute("""INSERT INTO hourly_metrics
            SELECT date_trunc('hour',created_at), source, model_version, label, count(*),
              count(*) FILTER(WHERE needs_review), count(true_label),
              count(*) FILTER(WHERE true_label=label), avg(confidence),
              percentile_cont(0.95) WITHIN GROUP(ORDER BY
                extract(epoch FROM (completed_at-created_at))*1000),
              count(*) FILTER(WHERE NOT needs_review) * 1.5
            FROM tickets WHERE status='done'
            GROUP BY 1,2,3,4""")
        duration = (time.perf_counter() - started) * 1000
        db.execute("INSERT INTO etl_runs(rows_written,duration_ms) VALUES (%s,%s)", (result.rowcount, duration))
        log.info("mart_refreshed rows=%s duration_ms=%.2f", result.rowcount, duration)
        return {"rows": result.rowcount, "duration_ms": duration}


if __name__ == "__main__":
    print(refresh_mart())
