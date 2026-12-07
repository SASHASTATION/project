"""Optional socketless test harness. NOT a substitute for real PostgreSQL/AMQP tests."""
# ruff: noqa: E402
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
os.environ["TEST_DATABASE_URL"] = "postgresql://test:test@localhost/test_ticketflow"
os.environ["MODEL_DIR"] = str(ROOT / "var/embedded/models")
os.environ["LOG_DIR"] = str(ROOT / "var/embedded/logs")

from psycopg.types.json import Jsonb
import pytest

process = subprocess.Popen(["node", str(Path(__file__).with_name("bridge.mjs"))],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def call(query, params=(), multi=False):
    def value(obj):
        if isinstance(obj, Jsonb):
            return obj.obj
        if isinstance(obj, (uuid.UUID, datetime)):
            return str(obj)
        return obj
    process.stdin.write(json.dumps({"sql": query, "params": [value(v) for v in params], "multi": multi}) + "\n")
    process.stdin.flush()
    line = process.stdout.readline()
    if not line:
        raise RuntimeError("PGlite bridge stopped")
    result = json.loads(line)
    if not result["ok"]:
        raise RuntimeError(result["error"])
    for row in result.get("rows", []):
        for field in result.get("fields", []):
            name, oid = field["name"], field["dataTypeID"]
            if row.get(name) is not None:
                if oid in (1184, 1114):
                    row[name] = datetime.fromisoformat(row[name].replace("Z", "+00:00"))
                elif oid == 1700:
                    row[name] = Decimal(row[name])
    return result


class Cursor:
    def __init__(self, result):
        self.result = result
        self.rowcount = result.get("affectedRows", len(result.get("rows", [])))

    def fetchone(self):
        return next(iter(self.result.get("rows", [])), None)

    def fetchall(self):
        return self.result.get("rows", [])


class Connection:
    """Minimal psycopg-shaped adapter over one embedded PostgreSQL session."""
    def __init__(self):
        self.in_transaction = False

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        if kind:
            self.rollback()
        else:
            self.commit()

    def execute(self, query, params=None):
        if not isinstance(query, str):
            query = query.as_string()
        if not self.in_transaction:
            call("BEGIN")
            self.in_transaction = True
        if params is not None:
            for index in range(len(params)):
                query = query.replace("%s", f"${index + 1}", 1)
        return Cursor(call(query, params or [], multi=params is None and query.count(";") > 1))

    def commit(self):
        if self.in_transaction:
            call("COMMIT")
            self.in_transaction = False

    def rollback(self):
        if self.in_transaction:
            call("ROLLBACK")
            self.in_transaction = False


import app.db
app.db.connect = Connection  # Applied before test collection imports API/worker modules.
try:
    exit_code = pytest.main(["tests", "-q", "--junitxml=reports/embedded-tests.xml"])
finally:
    process.stdin.close()
    process.wait(timeout=10)
sys.exit(exit_code)
