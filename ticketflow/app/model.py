import hashlib
import os
import threading
import time
import uuid

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.pipeline import FeatureUnion, Pipeline

from app.config import LABELS, MIN_F1, MODEL_DIR, THRESHOLD
from app.dataset import checksum, load


def normalize(text):
    return " ".join(text.lower().split())


def train(feedback=()):
    rows = load()
    train_rows = [r for r in rows if r["split"] == "train"]
    test_rows = [r for r in rows if r["split"] == "test"]
    heldout = {normalize(r["text"]) for r in test_rows}
    seen = {normalize(r["text"]) for r in train_rows}
    added = []
    for row in feedback:
        text = normalize(row["text"])
        if text not in heldout and text not in seen and row["label"] in LABELS:
            train_rows.append(row)
            added.append({"text": text, "label": row["label"]})
            seen.add(text)
    model = Pipeline([
        ("features", FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
        ])),
        ("classifier", LogisticRegression(C=8.0, max_iter=500, random_state=42)),
    ])
    model.fit([r["text"] for r in train_rows], [r["label"] for r in train_rows])
    y = [r["label"] for r in test_rows]
    predicted = model.predict([r["text"] for r in test_rows])
    f1 = float(f1_score(y, predicted, average="macro"))
    metrics = {"accuracy": float(accuracy_score(y, predicted)), "macro_f1": f1,
               "train_size": len(train_rows), "test_size": len(test_rows), "feedback_used": len(added),
               "dataset_sha256": checksum(),
               "feedback_sha256": hashlib.sha256(repr(sorted((r['text'], r['label']) for r in added)).encode()).hexdigest(),
               "labels": LABELS, "confusion_matrix": confusion_matrix(y, predicted, labels=LABELS).tolist(),
               "classification_report": classification_report(y, predicted, output_dict=True, zero_division=0),
               "quality_gate": f1 >= MIN_F1, "min_macro_f1": MIN_F1}
    return model, metrics


def save_artifact(model):
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    version = "v-" + uuid.uuid4().hex[:16]
    path = MODEL_DIR / f"{version}.joblib"
    temporary = path.with_suffix(".tmp")
    joblib.dump(model, temporary)
    os.replace(temporary, path)
    return version, str(path), hashlib.sha256(path.read_bytes()).hexdigest()


class ModelCache:
    """Immutable snapshots: old requests finish while the next snapshot is loaded."""
    def __init__(self):
        self._lock = threading.Lock()
        self._version = None
        self._model = None

    def load(self, version, path, sha256):
        with self._lock:
            if self._version != version:
                from pathlib import Path
                if hashlib.sha256(Path(path).read_bytes()).hexdigest() != sha256:
                    raise ValueError("Model artifact checksum mismatch")
                candidate = joblib.load(path)  # Only locally trained, trusted artifacts.
                candidate.predict(["Проверка модели"])
                self._model, self._version = candidate, version
            return self._model

    def predict(self, text, registry):
        started = time.perf_counter()
        model = self.load(registry["version"], registry["artifact_path"], registry["sha256"])
        scores = model.predict_proba([text])[0]
        index = int(np.argmax(scores))
        confidence = float(scores[index])
        features = model.named_steps["features"].transform([text])
        review = confidence < THRESHOLD or features.nnz == 0
        return {"label": str(model.classes_[index]), "confidence": confidence,
                "needs_review": review, "model_version": registry["version"],
                "scores": {str(c): float(s) for c, s in zip(model.classes_, scores)},
                "inference_ms": (time.perf_counter() - started) * 1000}


cache = ModelCache()
