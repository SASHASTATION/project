import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.db import connect
from app.dispatcher import dispatch_once
from app.etl import refresh_mart
from app.service import process_ticket, train_and_register

pytestmark = pytest.mark.integration


def test_outbox_idempotency_prediction_and_feedback(database):
    with TestClient(app) as client:
        response = client.post("/tickets", json={"text": "Не могу войти в личный кабинет"},
                               headers={"Idempotency-Key": "same-ticket"})
        assert response.status_code == 202
        ticket = response.json()
        duplicate = client.post("/tickets", json={"text": ticket["text"]}, headers={"Idempotency-Key": "same-ticket"})
        assert duplicate.json()["id"] == ticket["id"]
        assert client.post("/tickets", json={"text": "Хочу вернуть товар"},
                           headers={"Idempotency-Key": "same-ticket"}).status_code == 409
        with connect() as db:
            assert db.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 1
        result = process_ticket(ticket["id"])
        assert result["label"] == "account" and result["status"] == "done"
        first_completion = result["completed_at"]
        assert process_ticket(ticket["id"])["completed_at"] == first_completion
        assert client.put(f"/tickets/{ticket['id']}/feedback", json={"label": "account"}).status_code == 200
        data = client.get("/analytics").json()
        assert data["summary"]["live_accuracy"] == 1
        assert data["summary"]["labeled_manual"] == 1
        assert client.get("/history?label=account&source=manual").json()[0]["id"] == ticket["id"]


def test_demo_does_not_pollute_live_accuracy_or_feedback(database):
    with TestClient(app) as client:
        ids = client.post("/demo", json={"count": 4}).json()["ids"]
        for item in ids:
            process_ticket(item)
        data = client.get("/analytics").json()
        assert data["summary"]["live_accuracy"] is None
        assert data["summary"]["labeled_manual"] == 0
        assert data["summary"]["demo_accuracy"] is not None
        assert client.put(f"/tickets/{ids[0]}/feedback", json={"label": "account"}).status_code == 409
        result = train_and_register()
        assert result["metrics"]["feedback_used"] == 0


def test_retraining_activation_rollback_and_request_availability(database):
    with TestClient(app) as client:
        old = client.get("/models").json()[0]["version"]
        ticket = client.post("/predict", json={"text": "Пароль больше не работает, помогите авторизоваться"}).json()
        client.put(f"/tickets/{ticket['id']}/feedback", json={"label": "account"})
        job = client.post("/models/retrain").json()
        assert client.get("/readyz").status_code == 200
        result = train_and_register(job["id"])
        assert result["active"] and result["metrics"]["feedback_used"] == 1
        assert client.post("/predict", json={"text": "Где моя посылка"}).json()["model_version"] == result["version"]
        assert client.post(f"/models/{old}/activate").status_code == 200
        assert client.post("/predict", json={"text": "Где моя посылка"}).json()["model_version"] == old
        with connect() as db:
            assert db.execute("SELECT count(*) AS n FROM model_versions WHERE active").fetchone()["n"] == 1
        count = len(client.get("/models").json())
        train_and_register(job["id"])  # Redelivery does not train a second candidate.
        assert len(client.get("/models").json()) == count


def test_mart_rebuild_updates_late_feedback_without_duplicates(database):
    with TestClient(app) as client:
        ticket = client.post("/predict", json={"text": "Верните бракованный товар"}).json()
        refresh_mart()
        with connect() as db:
            assert db.execute("SELECT sum(labeled_count) AS n FROM hourly_metrics").fetchone()["n"] == 0
        client.put(f"/tickets/{ticket['id']}/feedback", json={"label": "returns"})
        refresh_mart()
        refresh_mart()
        with connect() as db:
            row = db.execute("SELECT sum(requests) AS n,sum(labeled_count) AS labeled FROM hourly_metrics").fetchone()
            assert row["n"] == 1 and row["labeled"] == 1


def test_outbox_commit_only_after_publish_confirm(database):
    class FakeChannel:
        def __init__(self):
            self.fail = True

        def basic_publish(self, **kwargs):
            if self.fail:
                raise ConnectionError("broker unavailable")

    channel = FakeChannel()
    with TestClient(app) as client:
        client.post("/tickets", json={"text": "Посылка задерживается"})
    with pytest.raises(ConnectionError):
        dispatch_once(channel)
    with connect() as db:
        assert db.execute("SELECT published_at FROM outbox").fetchone()["published_at"] is None
    channel.fail = False
    assert dispatch_once(channel) == 1
    assert dispatch_once(channel) == 0


def test_not_found_and_synchronous_inference(database):
    with TestClient(app) as client:
        assert client.get(f"/tickets/{uuid.uuid4()}").status_code == 404
        assert client.post("/models/missing/activate").status_code == 404
        result = client.post("/predict", json={"text": "С карты дважды списали деньги"})
        assert result.status_code == 200 and result.json()["label"] == "payment"
        assert client.get("/readyz").json()["status"] == "ready"


def test_quality_gate_rejects_bad_candidate(database, monkeypatch):
    import app.service as service
    original_train = service.train
    def bad_train(feedback):
        model, metrics = original_train(feedback)
        metrics.update(macro_f1=0.1, quality_gate=False)
        return model, metrics
    with TestClient(app) as client:
        old = client.get("/readyz").json()["active_model"]
        monkeypatch.setattr(service, "train", bad_train)
        job = client.post("/models/retrain").json()
        candidate = train_and_register(job["id"])
        assert not candidate["active"]
        assert client.get("/readyz").json()["active_model"] == old
        assert client.get("/models/jobs").json()[0]["status"] == "rejected"
        assert client.post(f"/models/{candidate['version']}/activate").status_code == 409


def test_three_processing_errors_mark_ticket_failed(database):
    from app.worker import record_failure
    with TestClient(app) as client:
        ticket = client.post("/tickets", json={"text": "Где моя посылка"}).json()
        assert record_failure(ticket["id"], "inference") is True
        assert record_failure(ticket["id"], "inference") is True
        assert record_failure(ticket["id"], "inference") is False
        assert client.get("/tickets/" + ticket["id"]).json()["status"] == "failed"


def test_grafana_panel_queries_execute(database):
    import json
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    dashboard = json.loads((root / "infra/grafana/dashboards/ticketflow.json").read_text())
    with connect() as db:
        for panel in dashboard["panels"]:
            query = panel["targets"][0]["rawSql"].replace("${source:sqlstring}", "'all'")
            query = re.sub(r"\$__timeFilter\((\w+)\)", r"\1 >= now()-interval '24 hours'", query)
            query = query.replace("$__timeGroupAlias(created_at,'1m')", "date_trunc('minute',created_at) AS time")
            db.execute(query).fetchall()


def test_dagster_job_really_materializes_mart(database):
    from app.definitions import support_analytics
    with TestClient(app) as client:
        client.post("/predict", json={"text": "Где моя посылка"})
    result = support_analytics.execute_in_process()
    assert result.success
    with connect() as db:
        assert db.execute("SELECT sum(requests) AS n FROM hourly_metrics").fetchone()["n"] == 1


def test_streamlit_ui_calls_api_and_displays_prediction(database, monkeypatch):
    from pathlib import Path
    import requests
    from streamlit.testing.v1 import AppTest
    root = Path(__file__).resolve().parents[1]
    with TestClient(app) as client:
        def local_request(method, url, **kwargs):
            from urllib.parse import urlsplit
            kwargs.pop("timeout", None)
            return client.request(method, urlsplit(url).path, **kwargs)
        monkeypatch.setattr(requests, "request", local_request)
        ui = AppTest.from_file(str(root / "app/ui.py"), default_timeout=30).run()
        assert not ui.exception
        ui.toggle[0].set_value(False)
        next(button for button in ui.button if button.label == "Классифицировать").click().run()
        assert not ui.exception
        assert any(metric.label == "Команда" and metric.value == "Доставка" for metric in ui.metric)
