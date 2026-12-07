from app.db import connect, initialize
from app.etl import refresh_mart
from app.service import train_and_register


def main():
    initialize()
    with connect() as db:
        exists = db.execute("SELECT 1 FROM model_versions WHERE active").fetchone()
    if not exists:
        result = train_and_register()
        if not result["active"]:
            raise RuntimeError("Initial model did not pass quality gate")
    refresh_mart()
    print("Bootstrap completed; model ready")


if __name__ == "__main__":
    main()
