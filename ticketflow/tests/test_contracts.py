import json
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from app.api import app
from app.definitions import defs


def test_api_input_validation_does_not_need_database():
    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.post("/tickets", json={"text": "     "}).status_code == 422
        assert client.post("/tickets", json={"text": "x" * 4001}).status_code == 422
        assert client.post("/demo", json={"count": 1000}).status_code == 422
        assert client.put("/tickets/not-a-uuid/feedback", json={"label": "delivery"}).status_code == 422
        assert client.get("/history?hours=-1").status_code == 422
        spec = client.get("/openapi.json").json()
        assert "/tickets" in spec["paths"]
        assert "/models/retrain" in spec["paths"]


def test_dagster_definitions_validate():
    from dagster import Definitions
    Definitions.validate_loadable(defs)
    assert {s.name for s in defs.get_repository_def().schedule_defs} == {
        "support_analytics_schedule", "retrain_model_schedule"}


def test_compose_provisioning_and_dashboard():
    root = Path(__file__).resolve().parents[1]
    compose = yaml.safe_load((root / "docker-compose.yml").read_text())
    assert {"api", "postgres", "rabbitmq", "worker", "trainer", "ui", "dagster-daemon", "grafana"} <= set(compose["services"])
    for service in compose["services"].values():
        for port in service.get("ports", []):
            assert port.startswith("127.0.0.1:")
    assert compose["services"]["bootstrap"]["restart"] == "no"
    dashboard = json.loads((root / "infra/grafana/dashboards/ticketflow.json").read_text())
    assert len(dashboard["panels"]) >= 10
    for panel in dashboard["panels"]:
        assert panel["datasource"]["uid"] == "ticketflow-postgres"
