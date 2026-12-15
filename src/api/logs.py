"""Structured JSON logs (one object per line) with run id and user id when known."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from src.api.config import get_settings
from src.api.sanitize import clean_text

_EXTRA = ("run_id", "user_id", "method", "path", "status", "ms", "pid", "action")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": clean_text(record.getMessage()),
        }
        for k in _EXTRA:
            v = getattr(record, k, None)
            if v is not None:
                out[k] = v
        if record.exc_info:
            out["exc"] = clean_text(self.formatException(record.exc_info))[-4000:]
        return json.dumps(out, default=str)


def setup_logging() -> None:
    root = logging.getLogger()
    if any(getattr(h, "_api_json", False) for h in root.handlers):
        return
    h = logging.StreamHandler(sys.stdout)
    h._api_json = True  # type: ignore[attr-defined]
    if get_settings().log_json:
        h.setFormatter(JsonFormatter())
    root.addHandler(h)
    root.setLevel(logging.INFO)
    for noisy in ("uvicorn.access", "httpx", "multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
