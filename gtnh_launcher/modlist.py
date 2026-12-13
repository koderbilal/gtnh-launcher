"""List the mods of an instance (name and version from each jar's mcmod.info, file name as fallback)."""

from __future__ import annotations

import json
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

MOD_SUFFIXES = (".jar", ".zip", ".litemod")
_VERSION_SPLIT = re.compile(r"[-_+ ]v?\d")


@dataclass
class ModInfo:
    file: str  # path relative to the mods folder
    name: str
    version: str
    modid: str
    size: int
    enabled: bool = True
    extra_mods: int = 0  # further mods bundled in the same jar


def _split_filename(filename: str) -> tuple[str, str]:
    stem = re.sub(r"\.(jar|zip|litemod)(\.disabled)?$", "", filename, flags=re.I)
    m = _VERSION_SPLIT.search(stem)
    if not m:
        return stem, ""
    return stem[: m.start()], stem[m.start() + 1 :].lstrip("vV")


def _parse_mcmod_info(text: str) -> list[dict]:
    text = text.lstrip("\ufeff")
    try:
        data = json.loads(text, strict=False)
    except ValueError:
        # many old mods ship sloppy JSON (trailing commas, comments)
        cleaned = re.sub(r",\s*([\]}])", r"\1", re.sub(r"^\s*//.*$", "", text, flags=re.M))
        try:
            data = json.loads(cleaned, strict=False)
        except ValueError:
            return []
    if isinstance(data, dict):
        data = data.get("modList") or data.get("modlist") or []
    return [m for m in data if isinstance(m, dict)] if isinstance(data, list) else []


def read_mod(path: Path, mods_dir: Path) -> ModInfo:
    rel = path.relative_to(mods_dir).as_posix()
    enabled = not path.name.endswith(".disabled")
    name, version = _split_filename(path.name)
    modid = ""
    extra = 0
    try:
        with zipfile.ZipFile(path) as zf:
            if "mcmod.info" in zf.namelist():
                mods = _parse_mcmod_info(zf.read("mcmod.info").decode("utf-8", errors="replace"))
                if mods:
                    first = mods[0]
                    name = str(first.get("name") or name).strip() or name
                    version = str(first.get("version") or version).strip() or version
                    modid = str(first.get("modid") or "")
                    extra = len(mods) - 1
    except (OSError, zipfile.BadZipFile, KeyError):
        pass
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    return ModInfo(rel, name, version, modid, size, enabled, extra)


def scan_mods(
    mods_dir: Path,
    progress: Optional[Callable[[int, int], None]] = None,
    workers: int = 8,
) -> list[ModInfo]:
    if not mods_dir.is_dir():
        return []
    files = [
        p
        for p in mods_dir.rglob("*")
        if p.is_file() and p.name.lower().removesuffix(".disabled").endswith(MOD_SUFFIXES)
    ]
    done = [0]

    def work(p: Path) -> ModInfo:
        info = read_mod(p, mods_dir)
        done[0] += 1
        if progress and done[0] % 25 == 0:
            progress(done[0], len(files))
        return info

    with ThreadPoolExecutor(max_workers=workers) as pool:
        mods = list(pool.map(work, files))
    mods.sort(key=lambda m: m.name.lower())
    return mods
