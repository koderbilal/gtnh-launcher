"""Find GTNH instances created by other launchers (Prism / MultiMC) so they can be upgraded into this launcher."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .cfg import find_version_in_text, read_cfg
from .instances import minecraft_dir


@dataclass
class ExternalInstance:
    path: Path
    name: str
    version: Optional[str]
    source: str  # which launcher it came from
    is_gtnh: bool


def candidate_data_dirs() -> list[tuple[str, Path]]:
    home = Path.home()
    found: list[tuple[str, Path]] = []
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        if appdata:
            found.append(("Prism Launcher", Path(appdata) / "PrismLauncher"))
            found.append(("MultiMC", Path(appdata) / "MultiMC"))
        found.append(("Prism Launcher (Scoop)", home / "scoop" / "apps" / "prismlauncher" / "current"))
    elif sys.platform == "darwin":
        found.append(("Prism Launcher", home / "Library" / "Application Support" / "PrismLauncher"))
    else:
        xdg = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
        found.append(("Prism Launcher", xdg / "PrismLauncher"))
        found.append(("Prism Launcher (Flatpak)", home / ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher"))
        found.append(("MultiMC", xdg / "multimc"))
    return found


def _instances_dir(data_dir: Path) -> Path:
    cfg = read_cfg(data_dir / "prismlauncher.cfg") or read_cfg(data_dir / "multimc.cfg")
    value = cfg.get("InstanceDir")
    if not value:
        return data_dir / "instances"
    p = Path(value)
    return p if p.is_absolute() else data_dir / p


def read_external(path: Path, source: str) -> Optional[ExternalInstance]:
    cfg_path = path / "instance.cfg"
    if not cfg_path.is_file():
        return None
    name = read_cfg(cfg_path).get("name") or path.name
    low = f"{name} {path.name}".lower()
    is_gtnh = (
        "gt new horizons" in low
        or "gt_new_horizons" in low
        or "gtnh" in low
        or (minecraft_dir(path) / "config" / "GregTech").is_dir()
    )
    return ExternalInstance(path, name, find_version_in_text(name) or find_version_in_text(path.name), source, is_gtnh)


def find_external_instances() -> list[ExternalInstance]:
    result: list[ExternalInstance] = []
    for label, data_dir in candidate_data_dirs():
        root = _instances_dir(data_dir)
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith((".", "_")) or not child.is_dir():
                continue
            inst = read_external(child, label)
            if inst:
                result.append(inst)
    result.sort(key=lambda i: (not i.is_gtnh, i.name.lower()))
    return result
