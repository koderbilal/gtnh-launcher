"""Where the launcher keeps its files (instances, shared libraries, assets, Java runtimes, cache)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "GTNH-Launcher"


def app_dir() -> Path:
    """Folder of the running executable (frozen build) or of the source checkout."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """Bundled read-only resources (PyInstaller unpacks them below sys._MEIPASS)."""
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) / "gtnh_launcher" if base else Path(__file__).resolve().parent


def data_dir() -> Path:
    """Root of all launcher data.

    Priority: $GTNH_LAUNCHER_HOME, a `portable.txt` next to the executable (data goes to ./data),
    then the platform's per-user application data folder.
    """
    override = os.environ.get("GTNH_LAUNCHER_HOME")
    home = Path.home()
    if override:
        path = Path(override).expanduser()
    elif (app_dir() / "portable.txt").exists():
        path = app_dir() / "data"
    elif sys.platform.startswith("win"):
        path = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / APP_DIR_NAME
    elif sys.platform == "darwin":
        path = home / "Library" / "Application Support" / APP_DIR_NAME
    else:
        path = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "gtnh-launcher"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sub(name: str) -> Path:
    path = data_dir() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def instances_dir() -> Path:
    return _sub("instances")


def libraries_dir() -> Path:
    return _sub("libraries")


def assets_dir() -> Path:
    return _sub("assets")


def java_dir() -> Path:
    return _sub("java")


def cache_dir() -> Path:
    return _sub("cache")


def logs_dir() -> Path:
    return _sub("logs")


def meta_dir() -> Path:
    return _sub("meta")
