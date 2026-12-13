"""Asset index + objects (sounds, languages, ...) shared by all instances."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .. import paths
from ..i18n import bi
from ..util import DownloadJob, LauncherError, Reporter, download_file, download_many, hash_file, read_json, safe_join
from .profile import AssetIndexInfo

RESOURCES_URL = "https://resources.download.minecraft.net/"
_HASH_RE = re.compile(r"[0-9a-f]{40}")


@dataclass
class AssetsResult:
    root: Path  # ${assets_root}: folder holding indexes/ and objects/
    game_assets: Path  # ${game_assets}: only differs for "virtual"/"map_to_resources" indexes


def _index_path(index_id: str) -> Path:
    return safe_join(paths.assets_dir() / "indexes", f"{index_id}.json")


def ensure_index(info: AssetIndexInfo, reporter: Reporter) -> dict:
    path = _index_path(info.id)
    data = read_json(path, None)
    if isinstance(data, dict) and isinstance(data.get("objects"), dict):
        if not info.sha1 or hash_file(path, "sha1") == info.sha1.lower():
            return data
    if not info.url:
        raise LauncherError(bi(f"{info.id} varlık dizini indirilemiyor", f"No download URL for asset index {info.id}"))
    reporter.log(bi(f"Varlık dizini indiriliyor: {info.id}", f"Downloading asset index: {info.id}"))
    download_file(info.url, path, reporter, label=bi("Varlık dizini", "Asset index"), checksum=info.sha1, algo="sha1")
    data = read_json(path, None)
    if not isinstance(data, dict) or not isinstance(data.get("objects"), dict):
        path.unlink(missing_ok=True)
        raise LauncherError(bi("Varlık dizini bozuk", "The asset index is corrupt"))
    return data


def object_path(file_hash: str) -> Path:
    file_hash = file_hash.lower()
    if not _HASH_RE.fullmatch(file_hash):  # the index is downloaded data: a hash is exactly 40 hex digits
        raise LauncherError(bi(f"Geçersiz varlık özeti: {file_hash[:60]!r}", f"Invalid asset hash: {file_hash[:60]!r}"))
    return paths.assets_dir() / "objects" / file_hash[:2] / file_hash


def ensure_assets(info: AssetIndexInfo, reporter: Reporter, game_dir: Optional[Path] = None) -> AssetsResult:
    index = ensure_index(info, reporter)
    objects: dict[str, dict] = index["objects"]
    jobs: dict[str, DownloadJob] = {}
    for meta in objects.values():
        file_hash = str(meta["hash"]).lower()
        if file_hash not in jobs:  # many names share one object (identical sounds): download each object once
            jobs[file_hash] = DownloadJob(
                url=f"{RESOURCES_URL}{file_hash[:2]}/{file_hash}",
                dest=object_path(file_hash),
                sha1=file_hash,
                size=int(meta.get("size") or 0) or None,
            )
    fetched = download_many(list(jobs.values()), reporter, label=bi("Oyun varlıkları", "Game assets"))
    if fetched:
        reporter.log(bi(f"{fetched} varlık indirildi", f"Downloaded {fetched} assets"))

    root = paths.assets_dir()
    result = AssetsResult(root=root, game_assets=root)
    target: Optional[Path] = None
    if index.get("virtual"):
        target = safe_join(root / "virtual", info.id)
    elif index.get("map_to_resources") and game_dir is not None:
        target = game_dir / "resources"
    if target is not None:
        result.game_assets = target
        _reconstruct(objects, target)
    return result


def _reconstruct(objects: dict[str, dict], target: Path) -> None:
    """Old clients read assets by their original names; copy the hashed objects there."""
    for name, meta in objects.items():
        dst = safe_join(target, name)  # names come from the downloaded index: they must stay inside `target`
        src = object_path(str(meta["hash"]))
        if not src.is_file() or (dst.is_file() and dst.stat().st_size == src.stat().st_size):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
