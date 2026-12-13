"""The launcher's own GTNH instances: install from an official pack zip, list, configure, delete."""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote, urlparse

from . import paths
from .archive import extract_zip, zip_instance_prefix
from .cfg import find_version_in_text, read_cfg, update_cfg
from .i18n import bi
from .sysinfo import default_memory_max_mb
from .util import LauncherError, Reporter, atomic_write_json, download_file, human_size, read_json
from .versions import GtnhVersion

SETTINGS_FILE = "launcher.json"

# Keys of launcher.json that the user can change in the "Customize" page.
SETTING_KEYS = ("memory_min", "memory_max", "java_path", "jvm_args", "width", "height", "fullscreen")


@dataclass
class Instance:
    path: Path
    name: str
    version: Optional[str]  # GTNH release this instance was installed from, e.g. "2.8.4"
    variant: str  # "modern" (Java 17+) or "java8"
    settings: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.path.name

    @property
    def game_dir(self) -> Path:
        return minecraft_dir(self.path)

    @property
    def mods_dir(self) -> Path:
        return self.game_dir / "mods"

    @property
    def memory_max(self) -> int:
        return int(self.settings.get("memory_max") or default_memory_max_mb())

    @property
    def memory_min(self) -> int:
        return int(self.settings.get("memory_min") or min(1024, self.memory_max))

    def save_settings(self, **values: Any) -> None:
        self.settings.update(values)
        data = read_json(self.path / SETTINGS_FILE, {}) or {}
        data.update({"name": self.name, "gtnh_version": self.version, "variant": self.variant})
        data["settings"] = {k: self.settings[k] for k in self.settings if k in SETTING_KEYS}
        atomic_write_json(self.path / SETTINGS_FILE, data)


def minecraft_dir(instance: Path) -> Path:
    """MultiMC-style instances use `.minecraft` unless only a legacy `minecraft` folder exists."""
    dot = instance / ".minecraft"
    plain = instance / "minecraft"
    if not dot.exists() and plain.exists():
        return plain
    return dot


def detect_variant(instance_dir: Path) -> str:
    """'modern' (LWJGL 3 / Java 17+) or 'java8' for an instance directory."""
    pack = read_json(instance_dir / "mmc-pack.json", {}) or {}
    uids = {c.get("uid") for c in pack.get("components", []) if isinstance(c, dict)}
    if "org.lwjgl3" in uids or (instance_dir / "patches" / "org.lwjgl3.json").exists():
        return "modern"
    return "java8" if uids else "modern"


def read_instance(path: Path) -> Optional[Instance]:
    if not (path / "mmc-pack.json").is_file():
        return None
    meta = read_json(path / SETTINGS_FILE, {}) or {}
    cfg_name = read_cfg(path / "instance.cfg").get("name")
    name = meta.get("name") or cfg_name or path.name
    version = meta.get("gtnh_version") or find_version_in_text(cfg_name or "") or find_version_in_text(path.name)
    return Instance(
        path=path,
        name=name,
        version=version,
        variant=meta.get("variant") or detect_variant(path),
        settings=dict(meta.get("settings") or {}),
    )


def list_instances() -> list[Instance]:
    root = paths.instances_dir()
    found = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if child.name.startswith((".", "_")) or not child.is_dir():
            continue
        inst = read_instance(child)
        if inst:
            found.append(inst)
    return found


def get_instance(instance_id: str) -> Optional[Instance]:
    path = paths.instances_dir() / instance_id
    return read_instance(path) if instance_id and path.is_dir() else None


def unique_dir(parent: Path, name: str) -> Path:
    safe = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in name).strip().rstrip(".") or "GTNH"
    candidate = parent / safe
    n = 2
    while candidate.exists():
        candidate = parent / f"{safe} ({n})"
        n += 1
    return candidate


def default_instance_name(version: GtnhVersion, variant: str) -> str:
    suffix = " (Java 8)" if variant == "java8" else ""
    return f"GT New Horizons {version.id}{suffix}"


def _check_space(path: Path, needed: int) -> None:
    path.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(path).free
    if free < needed:
        raise LauncherError(
            bi(
                f"Yetersiz disk alanı: {human_size(needed)} gerekli, {human_size(free)} boş ({path})",
                f"Not enough disk space: {human_size(needed)} needed, {human_size(free)} free ({path})",
            )
        )


def install_from_zip(
    zip_path: Path,
    name: str,
    reporter: Reporter,
    gtnh_version: Optional[str] = None,
    variant: Optional[str] = None,
) -> Instance:
    """Unpack a MultiMC/Prism-format GTNH pack zip as a new instance."""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            prefix = zip_instance_prefix(zf)
            unpacked = sum(i.file_size for i in zf.infolist())
    except zipfile.BadZipFile:
        raise LauncherError(bi("Zip dosyası bozuk", "The zip file is corrupt"))

    root = paths.instances_dir()
    _check_space(root, unpacked + (200 << 20))
    staging_root = root / ".staging"
    staging_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="gtnh-", dir=staging_root))
    try:
        reporter.log(bi("Paket çıkarılıyor…", "Extracting the pack…"))
        extract_zip(zip_path, staging, reporter, prefix=prefix, label=bi("Çıkarılıyor", "Extracting"))
        if not (staging / "mmc-pack.json").is_file():
            raise LauncherError(
                bi("Bu zip bir GTNH paketi değil (mmc-pack.json yok)", "This zip is not a GTNH pack (no mmc-pack.json)")
            )
        final = unique_dir(root, name)
        meta = {
            "name": name,
            "gtnh_version": gtnh_version or find_version_in_text(zip_path.name),
            "variant": variant or detect_variant(staging),
            "installed": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "settings": {},
        }
        (staging / SETTINGS_FILE).write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        update_cfg(staging / "instance.cfg", {"name": name})
        staging.rename(final)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        try:
            staging_root.rmdir()
        except OSError:
            pass
    inst = read_instance(final)
    assert inst is not None
    reporter.log(bi(f"Kuruldu: {final}", f"Installed: {final}"))
    return inst


def install_instance(
    version: GtnhVersion,
    variant: str,
    name: str,
    reporter: Reporter,
    keep_zip: bool = False,
) -> Instance:
    url = version.url_for(variant)
    if not url:
        raise LauncherError(
            bi(f"{version.id} için {variant} paketi yok", f"There is no {variant} pack for {version.id}")
        )
    zip_path = paths.cache_dir() / unquote(Path(urlparse(url).path).name)
    reporter.log(bi(f"Paket indiriliyor: {url}", f"Downloading the pack: {url}"))
    download_file(url, zip_path, reporter, label=f"GTNH {version.id}")
    try:
        inst = install_from_zip(zip_path, name, reporter, gtnh_version=version.id, variant=variant)
    except LauncherError:
        zip_path.unlink(missing_ok=True)  # a damaged download must not be reused by the next attempt
        raise
    if not keep_zip:
        zip_path.unlink(missing_ok=True)
    return inst


def delete_instance(inst: Instance) -> None:
    shutil.rmtree(inst.path)


def import_settings(old_instance: Path) -> dict[str, Any]:
    """Memory/JVM settings of another instance (ours or a Prism/MultiMC one), in our key names."""
    own = read_json(old_instance / SETTINGS_FILE, None)
    if isinstance(own, dict) and isinstance(own.get("settings"), dict):
        return {k: v for k, v in own["settings"].items() if k in ("memory_min", "memory_max", "jvm_args")}
    cfg = read_cfg(old_instance / "instance.cfg")
    result: dict[str, Any] = {}
    if cfg.get("OverrideMemory") == "true":
        for src, dst in (("MinMemAlloc", "memory_min"), ("MaxMemAlloc", "memory_max")):
            if cfg.get(src, "").isdigit():
                result[dst] = int(cfg[src])
    if cfg.get("OverrideJavaArgs") == "true" and cfg.get("JvmArgs"):
        result["jvm_args"] = cfg["JvmArgs"]
    return result
