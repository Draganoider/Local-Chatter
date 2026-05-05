"""Rotating file log under %APPDATA%/LocalChatter/logs."""
from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path


def _log_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    p = Path(base) / "LocalChatter" / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def init_logging(level: int = logging.INFO) -> None:
    fmt = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        file_handler = logging.handlers.RotatingFileHandler(
            _log_dir() / "local_chatter.log",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(fmt))
        handlers.append(file_handler)
    except OSError:
        pass

    logging.basicConfig(level=level, format=fmt, handlers=handlers, force=True)
