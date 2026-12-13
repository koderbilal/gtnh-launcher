"""Look and wording of the launcher. Everything here can be overridden by a `branding.json` file.

Lookup order for overrides: next to the executable, then in the data directory. Only the keys you
set are replaced, e.g. {"server": {"host": "play.example.com"}, "links": {"discord": "https://..."}}.
"""

from __future__ import annotations

import copy
from typing import Any

from . import paths
from .util import read_json

DEFAULTS: dict[str, Any] = {
    "app_name": "GTNH Launcher",
    "window_title": "GTNH Launcher | GT New Horizons",
    "pack_title": "GT NEW HORIZONS",
    # Shown after "GTNH <version> / MINECRAFT 1.7.10 / GREGTECH"
    "tags": ["MINECRAFT 1.7.10", "GREGTECH"],
    "tagline": {
        "tr": "Taş devrinden endüstriyel imparatorluğa, oradan yıldızlara.",
        "en": "From the Stone Age to an industrial empire, and on to the stars.",
    },
    # Player count shown as "Currently Active". Leave the host empty to hide the badge.
    "server": {"host": "", "port": 25565},
    "links": {"discord": "", "youtube": "", "kick": ""},
    # GitHub "owner/repo" used for the launcher update check. Empty disables it.
    "repo": "koderbilal/gtnh-launcher",
    # Optional paths to your own background image (jpg/png) and logo (png). Empty = the bundled ones.
    "background": "",
    "logo": "",
}


def _merge(base: dict, extra: dict) -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


def load() -> dict[str, Any]:
    result = copy.deepcopy(DEFAULTS)
    for folder in (paths.data_dir(), paths.app_dir()):  # the executable's folder wins
        override = read_json(folder / "branding.json", None)
        if isinstance(override, dict):
            _merge(result, override)
    return result
