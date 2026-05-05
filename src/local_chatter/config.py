"""User config persisted to %APPDATA%/LocalChatter/config.json."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


def _config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "LocalChatter"


CONFIG_PATH = _config_dir() / "config.json"


@dataclass
class AppConfig:
    username: str = "Anonymous"
    last_host_ip: str = ""
    last_port: int = 50_777
    last_input_device: str = ""
    last_output_device: str = ""

    @classmethod
    def load(cls) -> AppConfig:
        if not CONFIG_PATH.exists():
            return cls()
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("could not read config (%s) — using defaults", e)
            return cls()
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        try:
            return cls(**valid)
        except TypeError as e:
            logger.warning("config schema mismatch (%s) — using defaults", e)
            return cls()

    def save(self) -> None:
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        except OSError as e:
            logger.warning("could not save config: %s", e)
