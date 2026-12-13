"""Upgrade: install a newer pack as a new instance, then migrate the user's data (GTNH 'Method 1').

The old instance can be one of ours or a Prism/MultiMC instance folder; it is never modified."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from .i18n import bi
from .instances import Instance, import_settings, install_instance, minecraft_dir
from .packlist import remote_mod_files
from .util import LauncherError, Reporter, human_size
from .versions import GtnhVersion


@dataclass(frozen=True)
class Item:
    id: str
    rel: str  # path relative to the instance's .minecraft folder (posix style)


# Always migrated when present (step 2 of the official guide).
REQUIRED_ITEMS: tuple[Item, ...] = (
    Item("backups", "backups"),
    Item("vendingmachine", "config/vendingmachine/favourites"),
    Item("shaders_properties", "config/shaders.properties"),
    Item("esm", "ESM"),
    Item("journeymap", "journeymap"),
    Item("resourcepacks", "resourcepacks"),
    Item("saves", "saves"),
    Item("schematics", "schematics"),
    Item("screenshots", "screenshots"),
    Item("shaderpacks", "shaderpacks"),
    Item("tcnodetracker", "TCNodeTracker"),
    Item("visualprospecting", "visualprospecting"),
    Item("botaniavars", "BotaniaVars.dat"),
    Item("localconfig", "localconfig.cfg"),
    Item("options", "options.txt"),
    Item("optionsnf", "optionsnf.txt"),
    Item("servers", "servers.dat"),
)

# Opt-in customisations (step 3 of the official guide). Extra mods are handled separately.
OPTIONAL_ITEMS: tuple[Item, ...] = (
    Item("ingameinfo", "config/InGameInfoXML"),
    Item("pollution", "config/GregTech/Pollution.cfg"),
    Item("menu_music", "config/txloader/load/minecraft/sounds.json"),
    Item("space_elevator", "config/gtnhintergalactic.cfg"),
    Item("lwjgl3ify", "config/lwjgl3ify.cfg"),
    Item("tesla_tower", "config/tectech.cfg"),
    Item("tinkers_layout", "config/TinkersConstruct.cfg"),
    Item("serverutilities", "serverutilities"),
)

@dataclass
class MigrationOptions:
    optional: set[str] = field(default_factory=set)  # ids from OPTIONAL_ITEMS
    extra_mods: list[str] = field(default_factory=list)  # paths relative to .minecraft/mods
    copy_memory: bool = True
    copy_jvm_args: bool = False


def present_items(old_mc: Path, items: Iterable[Item]) -> list[Item]:
    return [i for i in items if (old_mc / i.rel).exists()]


_VERSION_SPLIT = re.compile(r"[-_+ ]v?\d")


def _mod_base(filename: str) -> str:
    stem = re.sub(r"\.(jar|zip|litemod)(\.disabled)?$", "", filename, flags=re.I)
    m = _VERSION_SPLIT.search(stem)
    return (stem[: m.start()] if m else stem).lower()


def _scan_mods(mc: Path) -> list[str]:
    mods = mc / "mods"
    found: list[str] = []
    if mods.is_dir():
        for dirpath, _, files in os.walk(mods):
            for f in files:
                if f.lower().endswith((".jar", ".zip", ".litemod")):
                    found.append((Path(dirpath) / f).relative_to(mods).as_posix())
    return sorted(found)


def find_user_mods(old_mc: Path, stock_files: Optional[Iterable[str]]) -> list[str]:
    """Mods in the old instance that aren't part of the stock pack (matched by name without version).

    With `stock_files=None` (stock list unavailable) every mod is returned so the user can pick.
    """
    old = _scan_mods(old_mc)
    if stock_files is None:
        return old
    known_names = {Path(f).name.lower() for f in stock_files}
    known_bases = {_mod_base(Path(f).name) for f in stock_files}
    return [r for r in old if Path(r).name.lower() not in known_names and _mod_base(Path(r).name) not in known_bases]


def detect_user_mods(
    old_instance: Path,
    versions: list[GtnhVersion],
    old_version_id: Optional[str],
    target: GtnhVersion,
    variant: str,
    old_variant: Optional[str] = None,
) -> tuple[list[str], bool]:
    """Return (user-added mods, whether a stock list was available).

    The stock list is the old pack's mod set plus the new pack's, both read remotely via Range requests. Without the
    OLD pack's list the mods you added cannot be told from the ones that merely belong to the old version, so then
    every mod is returned (and `known` is False) for the user to choose from.
    """
    old = next((v for v in versions if v.id.lower() == (old_version_id or "").lower()), None)
    old_url = old.url_for(old_variant or variant) if old else None
    old_names = remote_mod_files(old_url) if old_url else None
    if not old_names:
        return find_user_mods(minecraft_dir(old_instance), None), False
    target_url = target.url_for(variant)
    target_names = remote_mod_files(target_url) if target_url else None
    return find_user_mods(minecraft_dir(old_instance), set(old_names) | set(target_names or ())), True


def _walk_files(src: Path) -> list[Path]:
    """Every file below `src` (or `src` itself). Symbolic links are followed, so a world folder that is a link to
    another disk is copied as the real folder; links that loop back are skipped."""
    if not src.is_dir():
        return [src]
    files: list[Path] = []
    seen: set[str] = set()
    for dirpath, dirs, names in os.walk(src, followlinks=True):
        real = os.path.realpath(dirpath)
        if real in seen:
            dirs[:] = []
            continue
        seen.add(real)
        files += [Path(dirpath) / n for n in names]
    return files


def _copy_plan(plan: list[tuple[Path, Path]], reporter: Reporter) -> None:
    """Copy (src, dst) pairs; directories are merged, same-named files are replaced."""
    work: list[tuple[Path, Path, int]] = []
    for src, dst in plan:
        for f in _walk_files(src):
            target = dst / f.relative_to(src) if src.is_dir() else dst
            try:
                size = f.stat().st_size
            except OSError:
                continue  # a broken link or an unreadable file: nothing to carry over
            work.append((f, target, size))
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)  # keep empty folders
    total = sum(s for _, _, s in work) or 1
    reporter.log(bi(f"{len(work)} dosya, {human_size(total)}", f"{len(work)} files, {human_size(total)}"))
    done = 0
    for f, target, size in work:
        reporter.check_cancel()
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, target)
        try:
            shutil.copystat(f, target)
        except OSError:
            pass
        done += size
        reporter.progress(bi("Veriler aktarılıyor", "Migrating data"), min(done / total, 1.0))


def migrate(old_instance: Path, new_instance: Instance, opts: MigrationOptions, reporter: Reporter) -> None:
    old_mc, new_mc = minecraft_dir(old_instance), new_instance.game_dir
    if not old_mc.is_dir():
        raise LauncherError(bi(f"Eski örnekte .minecraft yok: {old_instance}", f"No .minecraft in {old_instance}"))
    new_mc.mkdir(parents=True, exist_ok=True)

    chosen = [i for i in OPTIONAL_ITEMS if i.id in opts.optional]
    items = present_items(old_mc, REQUIRED_ITEMS) + present_items(old_mc, chosen)
    plan = [(old_mc / i.rel, new_mc / i.rel) for i in items]
    for i in items:
        reporter.log(f"  + {i.rel}")
    new_bases = {_mod_base(Path(r).name) for r in _scan_mods(new_mc)}
    for rel in opts.extra_mods:
        src = old_mc / "mods" / rel
        if not src.is_file():
            continue
        if _mod_base(src.name) in new_bases:
            reporter.log("  - mods/" + rel + bi(" (yeni pakette zaten var)", " (already in the new pack)"))
            continue
        plan.append((src, new_mc / "mods" / rel))
        reporter.log(f"  + mods/{rel}")
    _copy_plan(plan, reporter)

    if opts.copy_memory or opts.copy_jvm_args:
        imported = import_settings(old_instance)
        values = {}
        if opts.copy_memory:
            values.update({k: v for k, v in imported.items() if k.startswith("memory_")})
        if opts.copy_jvm_args and "jvm_args" in imported:
            values["jvm_args"] = imported["jvm_args"]
        if values:
            new_instance.save_settings(**values)
            reporter.log("  + " + ", ".join(values))


def update_instance(
    old_instance: Path,
    version: GtnhVersion,
    variant: str,
    name: str,
    opts: MigrationOptions,
    reporter: Reporter,
    keep_zip: bool = False,
) -> Instance:
    new_instance = install_instance(version, variant, name, reporter, keep_zip)
    reporter.progress(bi("Veriler aktarılıyor", "Migrating data"), 0)
    try:
        migrate(old_instance, new_instance, opts, reporter)
    except BaseException:
        # Half-migrated saves are worse than none: drop the new instance so the old one stays the only copy.
        shutil.rmtree(new_instance.path, ignore_errors=True)
        reporter.log(
            bi(
                "Aktarım yarıda kaldı; yeni örnek silindi, eski örnek dokunulmadan duruyor.",
                "Migration interrupted; the new instance was removed and the old one is untouched.",
            )
        )
        raise
    reporter.log(
        bi(
            "Bitti. Dünyayı ilk açışınızda 'eksik blok/eşya' sorusu çıkarsa Evet deyin; sunucuda /fml confirm yazın.",
            "Done. Confirm the missing blocks/items prompt on first world load; on a server run /fml confirm.",
        )
    )
    return new_instance
