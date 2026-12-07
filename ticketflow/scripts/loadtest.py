"""End-to-end asynchronous throughput; Python stdlib only."""
import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from smoke_test import request, wait_for


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--output", default="reports/loadtest.json")
    args = parser.parse_args()
    if not 1 <= args.count <= 10000 or not 1 <= args.concurrency <= 64:
        parser.error("count 1..10000; concurrency 1..64")

    def run(index):
        started = time.perf_counter()
        row = request(args.url, "POST", "/tickets", {"text": f"Где моя посылка номер {index}", "source": "loadtest"},
                      headers={"Idempotency-Key": str(uuid4())})
        result = wait_for(lambda: request(args.url, "GET", "/tickets/" + row["id"]),
                          lambda r: r["status"] != "queued", args.timeout)
        if result["status"] != "done":
            raise RuntimeError(result)
        return (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        latencies = list(pool.map(run, range(args.count)))
    elapsed = time.perf_counter() - started
    result = {"count": args.count, "concurrency": args.concurrency, "elapsed_seconds": elapsed,
              "completed_requests_per_second": args.count / elapsed,
              "client_p50_ms": statistics.median(latencies),
              "client_p95_ms": sorted(latencies)[int((len(latencies) - 1) * 0.95)],
              "scope": "HTTP submit + broker + worker + result polling (500ms polling granularity)", "errors": 0}
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
