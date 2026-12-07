import sys

from app.db import connect

with connect() as db:
    row = db.execute("SELECT updated_at > now()-interval '120 seconds' AS ok FROM service_heartbeats WHERE service=%s",
                     (sys.argv[1],)).fetchone()
    sys.exit(0 if row and row["ok"] else 1)
