import psycopg
from psycopg.rows import dict_row

from app.config import DATABASE_URL, ROOT


def connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=5)


def initialize():
    with connect() as db:
        db.execute((ROOT / "infra/postgres/schema.sql").read_text())


def active_model(db):
    row = db.execute("SELECT * FROM model_versions WHERE active").fetchone()
    if row is None:
        raise RuntimeError("No active model; run bootstrap")
    return row


def heartbeat(db, service):
    db.execute("""INSERT INTO service_heartbeats(service, updated_at) VALUES (%s, now())
               ON CONFLICT(service) DO UPDATE SET updated_at=excluded.updated_at""", (service,))
