"""High-level "play" pipeline: Java -> libraries -> assets -> natives -> command line -> process."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from . import __version__, paths
from .i18n import bi
from .instances import Instance
from .javas import ensure_java, probe_java
from .mc.assets import AssetsResult, ensure_assets
from .mc.launch import (
    GameProcess,
    GameSettings,
    LaunchCommand,
    Session,
    build_command,
    ensure_libraries,
    extract_natives,
)
from .mc.library import RuntimeContext
from .mc.profile import LaunchProfile, load_profile
from .util import LauncherError, Reporter

LAUNCHER_NAME = "GTNH-Launcher"
DEFAULT_JAVA_MAJOR = 25


def default_java_major(available: list[int]) -> int:
    """Java 25 when the pack supports it, otherwise the newest supported major below it."""
    if not available or DEFAULT_JAVA_MAJOR in available:
        return DEFAULT_JAVA_MAJOR
    below = [m for m in available if m < DEFAULT_JAVA_MAJOR]
    return max(below) if below else min(available)


def pick_java_major(profile: LaunchProfile, variant: str) -> int:
    if profile.compatible_java_majors:
        return default_java_major(sorted(set(profile.compatible_java_majors)))
    return 8 if variant == "java8" else DEFAULT_JAVA_MAJOR


def resolve_java(instance: Instance, profile: LaunchProfile, reporter: Reporter) -> Path:
    custom = str(instance.settings.get("java_path") or "").strip()
    if custom:
        exe = Path(custom)
        if not exe.is_file():
            raise LauncherError(bi(f"Seçilen Java bulunamadı: {custom}", f"The selected Java was not found: {custom}"))
        major, _line = probe_java(exe, timeout=15)
        allowed = profile.compatible_java_majors
        if major is not None and allowed and major not in allowed:
            reporter.log(
                bi(
                    f"UYARI: Java {major} bu paketle uyumlu değil (uyumlu: {allowed}).",
                    f"WARNING: Java {major} is not in this pack's compatible list {allowed}.",
                )
            )
        return exe
    major = pick_java_major(profile, instance.variant)
    reporter.log(bi(f"Java {major} hazırlanıyor…", f"Preparing Java {major}…"))
    return ensure_java(paths.java_dir(), major, reporter)


def game_settings(instance: Instance, server_host: str = "", server_port: int = 25565) -> GameSettings:
    s = instance.settings
    return GameSettings(
        memory_min=instance.memory_min,
        memory_max=instance.memory_max,
        jvm_args=str(s.get("jvm_args") or ""),
        width=int(s.get("width") or 0),
        height=int(s.get("height") or 0),
        fullscreen=bool(s.get("fullscreen")),
        server_host=server_host,
        server_port=server_port,
    )


def prepare_launch(
    instance: Instance,
    session: Session,
    reporter: Reporter,
    *,
    server_host: str = "",
    server_port: int = 25565,
    ctx: Optional[RuntimeContext] = None,
    java: Optional[Path] = None,
    dry_run: bool = False,
) -> LaunchCommand:
    """Download whatever is missing and return the ready-to-run command. Safe to call repeatedly.

    With `dry_run` nothing is downloaded or extracted: the command is only assembled (for diagnostics)."""
    ctx = ctx or RuntimeContext.host()
    reporter.log(bi("Örnek okunuyor…", "Reading the instance…"))
    profile = load_profile(instance.path, ctx)
    assert profile.asset_index is not None
    natives_dir = instance.path / "natives"
    if dry_run:
        custom = str(instance.settings.get("java_path") or "")
        java = java or Path(custom or "java")
        assets = AssetsResult(paths.assets_dir(), paths.assets_dir())
    else:
        java = java or resolve_java(instance, profile, reporter)
        reporter.check_cancel()
        ensure_libraries(profile, instance.path, ctx, reporter)
        reporter.check_cancel()
        assets = ensure_assets(profile.asset_index, reporter, instance.game_dir)
        reporter.check_cancel()
        extract_natives(profile.native_jars(instance.path, ctx), natives_dir)
        instance.game_dir.mkdir(parents=True, exist_ok=True)
    return build_command(
        profile=profile,
        ctx=ctx,
        instance_dir=instance.path,
        game_dir=instance.game_dir,
        java=java,
        settings=game_settings(instance, server_host, server_port),
        session=session,
        assets=assets,
        natives_dir=natives_dir,
        launcher_name=LAUNCHER_NAME,
        launcher_version=__version__,
    )


def start_game(
    command: LaunchCommand,
    on_line: Callable[[str], None],
    on_exit: Callable[[int], None],
    instance_id: str = "",
) -> GameProcess:
    import time

    log_file = paths.logs_dir() / f"game-{instance_id or 'instance'}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    proc = GameProcess(command, on_line, on_exit, log_file=log_file)
    proc.start()
    _prune_logs()
    return proc


def _prune_logs(keep: int = 10) -> None:
    logs = sorted(paths.logs_dir().glob("game-*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in logs[keep:]:
        old.unlink(missing_ok=True)
