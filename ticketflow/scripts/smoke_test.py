"""End-to-end check of the actual Compose stack; Python stdlib only."""
import argparse
import json
import time
import urllib.request
import uuid


def request(base, method, path, body=None, headers=None):
    req = urllib.request.Request(base + path, method=method,
          data=json.dumps(body).encode() if body is not None else None,
          headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def wait_for(get, finished, timeout):
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        value = get()
        if finished(value):
            return value
        time.sleep(0.5)
    raise TimeoutError("Ожидание результата истекло; проверьте docker compose logs")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--skip-training", action="store_true")
    args = parser.parse_args()
    def call(method, path, body=None, **kw):
        return request(args.url, method, path, body, **kw)
    assert call("GET", "/readyz")["status"] == "ready"
    key = str(uuid.uuid4())
    payload = {"text": "Курьер опоздал, подскажите, куда уехала моя посылка?"}
    ticket = call("POST", "/tickets", payload, headers={"Idempotency-Key": key})
    duplicate = call("POST", "/tickets", payload, headers={"Idempotency-Key": key})
    assert ticket["id"] == duplicate["id"]
    result = wait_for(lambda: call("GET", "/tickets/" + ticket["id"]),
                      lambda r: r["status"] != "queued", args.timeout)
    assert result["status"] == "done" and result["label"] == "delivery", result
    call("PUT", f"/tickets/{ticket['id']}/feedback", {"label": "delivery"})
    assert call("GET", "/analytics?source=manual")["summary"]["labeled_manual"] >= 1
    demo = call("POST", "/demo", {"count": 5, "seed": 7})
    for item in demo["ids"]:
        result = wait_for(lambda: call("GET", "/tickets/" + item), lambda r: r["status"] != "queued", args.timeout)
        assert result["status"] == "done"
    if not args.skip_training:
        old_version = call("GET", "/readyz")["active_model"]
        job = call("POST", "/models/retrain")
        call("POST", "/predict", {"text": "Нужен чек за покупку"})
        result = wait_for(lambda: next(r for r in call("GET", "/models/jobs") if r["id"] == job["id"]),
                          lambda r: r["status"] in ("done", "failed", "rejected"), args.timeout)
        assert result["status"] in ("done", "rejected"), result
        call("POST", f"/models/{old_version}/activate")
        assert call("GET", "/readyz")["active_model"] == old_version
    print("OK: API → outbox → RabbitMQ → inference; feedback, demo, model update/rollback")


if __name__ == "__main__":
    main()
