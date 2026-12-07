import math

import pytest

from app.config import LABELS
from app.dataset import checksum, demo_samples, load
from app.model import ModelCache, save_artifact, train


@pytest.fixture(scope="module")
def trained():
    return train()


def test_dataset_split_is_by_phrase_family():
    rows = load()
    training = [r for r in rows if r["split"] == "train"]
    test = [r for r in rows if r["split"] == "test"]
    assert len(training) == 512 and len(test) == 120
    assert set(r["group"] for r in training).isdisjoint(r["group"] for r in test)
    assert set(r["text"] for r in training).isdisjoint(r["text"] for r in test)
    assert all(sum(r["label"] == c for r in test) == 30 for c in LABELS)
    assert len(checksum()) == 64


def test_quality_on_unseen_phrase_families(trained):
    _, metrics = trained
    assert metrics["macro_f1"] >= 0.75
    assert metrics["quality_gate"]
    assert sum(sum(row) for row in metrics["confusion_matrix"]) == 120


def test_feedback_does_not_insert_exact_heldout_texts(trained):
    row = next(r for r in load() if r["split"] == "test")
    _, metrics = train([row, {"text": "Не могу авторизоваться через новый номер", "label": "account"}] * 2)
    assert metrics["feedback_used"] == 1
    assert metrics["train_size"] == 513


def test_prediction_scores_checksum_and_unknown_text(trained, tmp_path, monkeypatch):
    import app.model as module
    monkeypatch.setattr(module, "MODEL_DIR", tmp_path)
    version, path, sha = save_artifact(trained[0])
    registry = {"version": version, "artifact_path": path, "sha256": sha}
    cache = ModelCache()
    result = cache.predict("Где моя посылка, курьер задерживается", registry)
    assert result["label"] == "delivery"
    assert math.isclose(sum(result["scores"].values()), 1)
    assert cache.predict("𐍈𐍈𐍈𐍈𐍈", registry)["needs_review"]
    with pytest.raises(ValueError, match="checksum"):
        ModelCache().load(version, path, "invalid")


def test_demo_is_reproducible():
    assert demo_samples(20, 42) == demo_samples(20, 42)
