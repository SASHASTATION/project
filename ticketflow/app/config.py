import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://ticketflow:ticketflow@localhost:5432/ticketflow")
AMQP_URL = os.getenv("AMQP_URL", "amqp://ticketflow:ticketflow@localhost:5672/%2F")
MODEL_DIR = Path(os.getenv("MODEL_DIR", str(ROOT / "var/models")))
LOG_DIR = Path(os.getenv("LOG_DIR", str(ROOT / "var/logs")))
THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.60"))
MIN_F1 = float(os.getenv("MIN_MACRO_F1", "0.75"))
LABELS = ["account", "delivery", "payment", "returns"]
LABEL_NAMES = {"account": "Аккаунт", "delivery": "Доставка", "payment": "Оплата", "returns": "Возврат"}
INFERENCE_QUEUE = "ticketflow.inference"
TRAINING_QUEUE = "ticketflow.training"
