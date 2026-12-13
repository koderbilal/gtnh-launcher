"""Player skins for the avatar in the header (display only; the game fetches its own)."""

from __future__ import annotations

import base64
import json
import time
from typing import Optional

from .. import paths
from ..util import LauncherError, fetch_bytes, fetch_json
from .accounts import Account

MAX_AGE = 24 * 3600


def _lookup_skin_url(name: str) -> str:
    """Public skin of a Minecraft account with this name (empty when there is none)."""
    profile = fetch_json(f"https://api.mojang.com/users/profiles/minecraft/{name}")
    uuid = (profile or {}).get("id")
    if not uuid:
        return ""
    data = fetch_json(f"https://sessionserver.mojang.com/session/minecraft/profile/{uuid}")
    for prop in data.get("properties", []):
        if prop.get("name") == "textures":
            textures = json.loads(base64.b64decode(prop["value"]).decode("utf-8"))
            return str(textures.get("textures", {}).get("SKIN", {}).get("url", "")).replace("http://", "https://", 1)
    return ""


def fetch_skin_png(account: Account) -> Optional[bytes]:
    """PNG bytes of the account's skin, cached for a day; None when it can't be found (use the default head)."""
    cache = paths.cache_dir() / "skins"
    cache.mkdir(parents=True, exist_ok=True)
    file = cache / (account.id.replace(":", "_") + ".png")
    if file.is_file() and time.time() - file.stat().st_mtime < MAX_AGE:
        return file.read_bytes()
    try:
        url = account.skin_url or _lookup_skin_url(account.name)
        if not url:
            return file.read_bytes() if file.is_file() else None
        data = fetch_bytes(url, timeout=15, retries=2)
    except (LauncherError, ValueError, KeyError, OSError):
        return file.read_bytes() if file.is_file() else None
    file.write_bytes(data)
    return data
