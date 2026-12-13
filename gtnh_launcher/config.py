"""User settings stored as JSON (config.json in the data directory)."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Optional

from . import _build_info, paths
from .util import atomic_write_json, read_json

DEFAULTS: dict[str, Any] = {
    "language": "",  # "" = follow the OS
    "current_instance": "",
    "current_account": "",
    "hide_on_launch": True,  # hide the window while the game runs
    "ms_client_id": "",  # overrides the build-time Azure application ID
    "show_beta": False,
    "show_daily": False,
    "check_updates": True,
    "server_host": "",  # overrides branding.json
    "server_port": 0,
    "join_server": False,  # connect to the server straight after the game starts
}


class Settings:
    def __init__(self, path: Optional[Path] = None):
        self.path = path or (paths.data_dir() / "config.json")
        self._lock = threading.Lock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        stored = read_json(self.path, {})
        if isinstance(stored, dict):
            self._data.update(stored)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, DEFAULTS.get(key) if default is None else default)

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = value
            atomic_write_json(self.path, self._data)

    def update(self, **values: Any) -> None:
        with self._lock:
            self._data.update(values)
            atomic_write_json(self.path, self._data)


def ms_client_id(settings: "Settings") -> str:
    """Azure application ID for Microsoft sign-in: the user's setting, then $GTNH_MS_CLIENT_ID, then the build's."""
    return str(settings.get("ms_client_id") or os.environ.get("GTNH_MS_CLIENT_ID") or _build_info.MS_CLIENT_ID or "")
