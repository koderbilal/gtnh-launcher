"""Check GitHub for a newer release of the launcher itself (notification only; nothing is replaced automatically)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import __version__
from .mc.version import compare_versions
from .util import LauncherError, fetch_json


@dataclass
class ReleaseInfo:
    tag: str
    url: str


def latest_release(repo: str) -> Optional[ReleaseInfo]:
    if not repo or "/" not in repo:
        return None
    try:
        data = fetch_json(
            f"https://api.github.com/repos/{repo}/releases/latest",
            timeout=10,
            headers={"Accept": "application/vnd.github+json"},
        )
    except (LauncherError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("tag_name") or data.get("draft"):
        return None
    return ReleaseInfo(str(data["tag_name"]), str(data.get("html_url") or f"https://github.com/{repo}/releases"))


def is_newer(tag: str, current: str = __version__) -> bool:
    """True when `tag` (e.g. "v1.2.0") is newer than the running version; development builds never nag."""
    if current.endswith("-dev"):
        return False
    return compare_versions(tag.lstrip("vV"), current.lstrip("vV")) > 0


def check(repo: str) -> Optional[ReleaseInfo]:
    release = latest_release(repo)
    return release if release and is_newer(release.tag) else None
