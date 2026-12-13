"""Fetch the official GTNH release manifest (the one gtnewhorizons.com/version-history uses)."""

from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass
from typing import Optional

from .util import LauncherError, fetch_json

MANIFEST_URLS = (
    "https://www.gtnewhorizons.com/versions.json",
    "https://raw.githubusercontent.com/GTNewHorizons/GTNewHorizons.github.io/master/public/versions.json",
    "https://cdn.jsdelivr.net/gh/GTNewHorizons/GTNewHorizons.github.io@master/public/versions.json",
    "https://api.github.com/repos/GTNewHorizons/GTNewHorizons.github.io/contents/public/versions.json",
)

# Daily builds are published as GitHub releases (kept for roughly two weeks) by the DreamAssemblerXXL workflow.
DAILY_RELEASES_URL = "https://api.github.com/repos/GTNewHorizons/GTNH-Daily-Builds/releases?per_page=100"

LTS_MAJORS = (8, 11, 17, 21, 25)


@dataclass
class GtnhVersion:
    id: str
    title: str
    release_date: str  # YYYY/MM/DD
    max_java: int
    java8_url: Optional[str]
    modern_url: Optional[str]
    changelog_url: Optional[str]
    is_daily: bool = False

    @property
    def is_stable(self) -> bool:
        return not self.is_daily and bool(re.fullmatch(r"\d+\.\d+\.\d+", self.id))

    @property
    def channel(self) -> str:
        if self.is_daily:
            return "daily"
        return "stable" if self.is_stable else "beta"

    def url_for(self, variant: str) -> Optional[str]:
        return self.java8_url if variant == "java8" else self.modern_url

    def recommended_majors(self, variant: str) -> list[int]:
        """Java majors this pack is known to run on (LTS releases plus the newest supported)."""
        if variant == "java8":
            return [8]
        majors = [m for m in LTS_MAJORS if 17 <= m <= self.max_java]
        if self.max_java not in majors:
            majors.append(self.max_java)
        return sorted(majors, reverse=True)

    def all_majors(self, variant: str) -> list[int]:
        if variant == "java8":
            return [8]
        return list(range(self.max_java, 16, -1))


def _changelog(description: str) -> Optional[str]:
    m = re.search(r'href="([^"]+)"', description or "")
    return m.group(1) if m else None


def parse_manifest(data: dict) -> list[GtnhVersion]:
    versions: list[GtnhVersion] = []
    for vid, v in data.items():
        mmc = v.get("mmc") or {}
        if not mmc:
            continue
        versions.append(
            GtnhVersion(
                id=vid,
                title=v.get("title", ""),
                release_date=v.get("releaseDate", ""),
                max_java=int(v.get("maxJavaVersion") or 21),
                java8_url=mmc.get("java8Url"),
                modern_url=mmc.get("java17_2XUrl"),
                changelog_url=_changelog(v.get("description", "")),
            )
        )
    versions.sort(key=lambda x: x.release_date, reverse=True)
    return versions


def _load_manifest(url: str):
    data = fetch_json(url)
    if isinstance(data, dict) and data.get("encoding") == "base64" and "content" in data:
        data = json.loads(base64.b64decode(data["content"]).decode("utf-8"))  # GitHub contents API
    return data


def fetch_versions() -> list[GtnhVersion]:
    errors: list[str] = []
    override = os.environ.get("GTNH_MANIFEST_URL")  # for testing/mirrors
    for url in ((override,) if override else MANIFEST_URLS):
        try:
            return parse_manifest(_load_manifest(url))
        except Exception as e:  # try the next mirror
            errors.append(f"- {url}\n  {type(e).__name__}: {e}")
    raise LauncherError("Sürüm listesi alınamadı / Could not fetch version list:\n" + "\n".join(errors))


def parse_daily_releases(data: list) -> list[GtnhVersion]:
    """Turn GTNH-Daily-Builds GitHub releases into versions; the Prism zips are the release assets."""
    versions: list[GtnhVersion] = []
    for rel in data:
        if rel.get("draft"):
            continue
        java8_url = modern_url = None
        max_java = 0
        for asset in rel.get("assets") or []:
            name, url = asset.get("name", ""), asset.get("browser_download_url")
            if re.search(r"-mmcprism-java8\.zip$", name):
                java8_url = url
            elif m := re.search(r"-mmcprism-java(\d+)-(\d+)\.zip$", name):
                modern_url, max_java = url, int(m.group(2))
        if not (java8_url or modern_url):
            continue
        versions.append(
            GtnhVersion(
                id=rel["tag_name"],
                title=rel.get("name") or rel["tag_name"],
                release_date=(rel.get("published_at") or "")[:10].replace("-", "/"),
                max_java=max_java or 21,
                java8_url=java8_url,
                modern_url=modern_url,
                changelog_url=rel.get("html_url"),
                is_daily=True,
            )
        )
    versions.sort(key=lambda x: (x.release_date, _build_number(x.id)), reverse=True)
    return versions


def _build_number(version_id: str) -> int:
    m = re.search(r"\+(\d+)$", version_id)
    return int(m.group(1)) if m else 0


def fetch_daily_versions() -> list[GtnhVersion]:
    url = os.environ.get("GTNH_DAILY_URL") or DAILY_RELEASES_URL  # override for testing/mirrors
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GITHUB_TOKEN"):  # lifts the anonymous rate limit
        headers["Authorization"] = f"Bearer {token}"
    try:
        return parse_daily_releases(fetch_json(url, headers=headers))
    except (LauncherError, ValueError, TypeError, KeyError) as e:
        raise LauncherError(f"Günlük sürüm listesi alınamadı / Could not fetch daily builds: {e}")


def major_minor(version_id: str) -> Optional[tuple[int, int]]:
    m = re.match(r"(\d+)\.(\d+)", version_id or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def upgrade_skips_major(old_id: Optional[str], new_id: str) -> bool:
    """GTNH advises updating one minor series (2.6 -> 2.7 -> 2.8) at a time."""
    a, b = major_minor(old_id or ""), major_minor(new_id)
    if not a or not b or a[0] != b[0]:
        return bool(a and b and a[0] != b[0])
    return b[1] - a[1] > 1
