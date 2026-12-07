import json
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from app.config import LOG_DIR


class JsonFormatter(logging.Formatter):
    def format(self, record):
        value = {"time": datetime.now(timezone.utc).isoformat(), "level": record.levelname,
                 "service": record.name, "event": record.getMessage()}
        if record.exc_info:
            value["exception"] = self.formatException(record.exc_info)
        return json.dumps(value, ensure_ascii=False)


def get_logger(service):
    logger = logging.getLogger(service)
    if not logger.handlers:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        for handler in [logging.StreamHandler(), RotatingFileHandler(
                LOG_DIR / f"{service}-{os.getenv('HOSTNAME', 'local')}.jsonl",
                maxBytes=5_000_000, backupCount=3, encoding="utf-8")]:
            handler.setFormatter(JsonFormatter())
            logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
