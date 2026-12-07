import os

import pytest


@pytest.fixture
def database():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable database with 'test' in its name")
    from psycopg.conninfo import conninfo_to_dict
    assert "test" in conninfo_to_dict(url)["dbname"], "Refusing to truncate a non-test database"
    import app.db as module
    original = module.DATABASE_URL
    module.DATABASE_URL = url
    module.initialize()
    with module.connect() as db:
        db.execute("""TRUNCATE tickets,outbox,training_jobs,model_versions,hourly_metrics,etl_runs,
                   service_heartbeats RESTART IDENTITY CASCADE""")
    from app.service import train_and_register
    train_and_register()
    yield
    module.DATABASE_URL = original
