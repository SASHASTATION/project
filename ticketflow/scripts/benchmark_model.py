"""ML pipeline benchmark. Excludes HTTP, broker and database."""
import json
import platform
import time
from pathlib import Path

import numpy as np
import sklearn

from app.model import train


def main():
    model, metrics = train()
    text = "Курьер опоздал, где находится моя посылка?"
    for _ in range(20):
        model.predict_proba([text])
    timings = []
    for _ in range(1000):
        started = time.perf_counter()
        model.predict_proba([text])
        timings.append((time.perf_counter() - started) * 1000)
    result = {"iterations": 1000, "p50_ms": float(np.percentile(timings, 50)),
              "p95_ms": float(np.percentile(timings, 95)), "python": platform.python_version(),
              "platform": platform.machine(), "sklearn": sklearn.__version__,
              "scope": "warm model.predict_proba only; excludes database, broker and HTTP"}
    Path("reports").mkdir(exist_ok=True)
    Path("reports/model_benchmark.json").write_text(json.dumps(result, indent=2))
    Path("reports/baseline_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
