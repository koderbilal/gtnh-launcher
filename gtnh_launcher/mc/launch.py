"""Build the Java command line for a resolved profile, extract natives and run the game."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from .. import paths
from ..i18n import bi
from ..util import DownloadJob, LauncherError, Reporter, download_many, win_short_path
from .assets import AssetsResult
from .library import Library, RuntimeContext
from .profile import LaunchProfile

_VAR_RE = re.compile(r"\$\{(\w+)\}")
MIN_SECRET_LENGTH = 8  # shorter values (such as the offline "0" token) would blank out ordinary text


@dataclass
class Session:
    """What the game needs to know about the signed-in player."""

    name: str
    uuid: str  # 32 hex digits, no dashes
    access_token: str = "0"
    user_type: str = "legacy"  # "msa" for Microsoft accounts


@dataclass
class GameSettings:
    memory_min: int = 1024  # MB
    memory_max: int = 4096  # MB
    jvm_args: str = ""
    width: int = 0
    height: int = 0
    fullscreen: bool = False
    server_host: str = ""
    server_port: int = 25565


def redact(text: str, secrets: Sequence[str]) -> str:
    """Replace every known secret (access token, session id) in `text`. Minecraft 1.7.10 itself prints its session
    id ("token:<access token>:<uuid>") into its log, so game output has to go through this too."""
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) >= MIN_SECRET_LENGTH and secret in text:
            text = text.replace(secret, "<hidden>")
    return text


@dataclass
class LaunchCommand:
    args: list[str]
    cwd: Path
    env: dict[str, str]
    natives_dir: Path
    classpath: list[Path] = field(default_factory=list)
    secrets: list[str] = field(default_factory=list)  # must never reach the screen or a log file

    def describe(self) -> str:
        """The command line for the log, with secrets hidden."""
        shown = [redact(a, self.secrets) for a in self.args]
        for i, a in enumerate(shown[:-1]):
            if a in ("--accessToken", "--session"):
                shown[i + 1] = "<hidden>"
        return " ".join(f'"{a}"' if " " in a else a for a in shown)


def split_args(text: str) -> list[str]:
    """Split a command line into arguments: spaces separate them and double quotes group words, also in the middle
    of a word (-Dpath="C:\\Program Files\\x"). Backslashes stay literal so Windows paths survive."""
    args: list[str] = []
    current: list[str] = []
    in_quotes = started = False  # `started` tells an empty quoted argument ("") from no argument at all
    for ch in text or "":
        if ch == '"':
            in_quotes = not in_quotes
            started = True
        elif ch.isspace() and not in_quotes:
            if started:
                args.append("".join(current))
                current, started = [], False
        else:
            current.append(ch)
            started = True
    if started:
        args.append("".join(current))
    return args


def replace_vars(token: str, variables: dict[str, str]) -> str:
    return _VAR_RE.sub(lambda m: variables.get(m.group(1), m.group(0)), token)


def ensure_libraries(profile: LaunchProfile, instance_dir: Path, ctx: RuntimeContext, reporter: Reporter) -> None:
    """Download every missing library; local ones (shipped in the pack) must already be in the instance."""
    jobs: list[DownloadJob] = []
    missing: list[str] = []
    for lib in profile.all_libraries():
        dest = profile.library_path(lib, instance_dir, ctx)
        if lib.is_local():
            if not dest.is_file():
                missing.append(dest.name)
            continue
        art = lib.download(ctx)
        if art is not None:
            jobs.append(DownloadJob(art.url, dest, art.sha1, art.size))
    if missing:
        raise LauncherError(
            bi(
                "Paketle gelen kütüphaneler eksik: " + ", ".join(missing) + ". Sürümü yeniden kurun.",
                "Libraries that ship with the pack are missing: " + ", ".join(missing) + ". Reinstall the version.",
            )
        )
    fetched = download_many(jobs, reporter, label=bi("Kütüphaneler", "Libraries"))
    if fetched:
        reporter.log(bi(f"{fetched} kütüphane indirildi", f"Downloaded {fetched} libraries"))


def extract_natives(jars: list[tuple[Library, Path]], dest: Path) -> None:
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    for lib, jar in jars:
        if not jar.is_file():
            raise LauncherError(bi(f"Yerel kütüphane eksik: {jar.name}", f"Native library missing: {jar.name}"))
        with zipfile.ZipFile(jar) as zf:
            for info in zf.infolist():
                name = info.filename
                if info.is_dir() or name.startswith("META-INF/") or any(name.startswith(p) for p in lib.extract_exclude):
                    continue
                target = (dest / name).resolve()
                if root not in target.parents:
                    raise LauncherError(bi(f"Güvensiz arşiv yolu: {name}", f"Unsafe archive path: {name}"))
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)


def java_launch_exe(java: Path) -> Path:
    """Console-subsystem java so its output can be captured (the window is hidden by CREATE_NO_WINDOW)."""
    if java.name.lower() == "javaw.exe" and (java.with_name("java.exe")).is_file():
        return java.with_name("java.exe")
    return java


def build_command(
    *,
    profile: LaunchProfile,
    ctx: RuntimeContext,
    instance_dir: Path,
    game_dir: Path,
    java: Path,
    settings: GameSettings,
    session: Session,
    assets: AssetsResult,
    natives_dir: Path,
    launcher_name: str,
    launcher_version: str,
) -> LaunchCommand:
    classpath = profile.classpath(instance_dir, ctx)
    sep = os.pathsep
    classpath_str = sep.join(win_short_path(str(p)) for p in classpath)
    natives = win_short_path(str(natives_dir))

    args: list[str] = [str(java_launch_exe(java))]
    low, high = sorted((settings.memory_min, settings.memory_max))
    if high > 0:
        args += [f"-Xms{max(low, 256)}m", f"-Xmx{high}m"]
    args += split_args(settings.jvm_args)
    if ctx.system == "windows":
        args.append("-XX:HeapDumpPath=MojangTricksIntelDriversForPerformance_javaw.exe_minecraft.exe.heapdump")
    if ctx.system == "osx" and "FirstThreadOnMacOS" in profile.traits:
        args.append("-XstartOnFirstThread")
    args += profile.jvm_args
    args += [
        f"-Djava.library.path={natives}",
        f"-Dnet.java.games.input.librarypath={natives}",
        f"-Dminecraft.launcher.brand={launcher_name}",
        f"-Dminecraft.launcher.version={launcher_version}",
    ]
    if profile.has_component("org.lwjgl"):  # LWJGL 2 looks for its natives through this property
        args.append(f"-Dorg.lwjgl.librarypath={natives}")
    args += ["-cp", classpath_str, profile.main_class]

    assert profile.asset_index is not None
    variables = {
        "auth_player_name": session.name,
        "auth_uuid": session.uuid,
        "auth_access_token": session.access_token,
        "auth_session": f"token:{session.access_token}:{session.uuid}",
        "user_properties": "{}",
        "user_type": session.user_type,
        "version_name": profile.minecraft_version,
        "version_type": profile.version_type or "release",
        "game_directory": str(game_dir),
        "assets_root": str(assets.root),
        "assets_index_name": profile.asset_index.id,
        "game_assets": str(assets.game_assets),
        "natives_directory": natives,
        "launcher_name": launcher_name,
        "launcher_version": launcher_version,
        "library_directory": str(paths.libraries_dir()),
        "classpath": classpath_str,
        "classpath_separator": sep,
        "profile_name": launcher_name,
        "clientid": "",
        "auth_xuid": "",
    }
    game: list[str] = split_args(profile.minecraft_arguments)
    for tweaker in profile.tweakers:
        game += ["--tweakClass", tweaker]
    if settings.fullscreen:
        game.append("--fullscreen")
    elif settings.width > 0 and settings.height > 0:
        game += ["--width", str(settings.width), "--height", str(settings.height)]
    if settings.server_host:
        game += ["--server", settings.server_host, "--port", str(settings.server_port or 25565)]
    args += [replace_vars(a, variables) for a in game]

    env = dict(os.environ)
    secrets = [session.access_token, f"token:{session.access_token}:{session.uuid}"]
    return LaunchCommand(args=args, cwd=game_dir, env=env, natives_dir=natives_dir, classpath=classpath, secrets=secrets)


class GameProcess:
    """The running game: output is forwarded line by line, `on_exit` gets the exit code."""

    def __init__(
        self,
        command: LaunchCommand,
        on_line: Callable[[str], None],
        on_exit: Callable[[int], None],
        log_file: Optional[Path] = None,
    ):
        self.command = command
        self._on_line = on_line
        self._on_exit = on_exit
        self._log_file = log_file
        self.process: Optional[subprocess.Popen] = None

    def start(self) -> None:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
        self.command.cwd.mkdir(parents=True, exist_ok=True)
        try:
            self.process = subprocess.Popen(
                self.command.args,
                cwd=str(self.command.cwd),
                env=self.command.env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=flags,
            )
        except OSError as e:
            raise LauncherError(bi(f"Java başlatılamadı: {e}", f"Could not start Java: {e}"))
        threading.Thread(target=self._pump, name="game-output", daemon=True).start()

    def _pump(self) -> None:
        assert self.process is not None and self.process.stdout is not None
        log = None
        try:
            if self._log_file:
                self._log_file.parent.mkdir(parents=True, exist_ok=True)
                log = open(self._log_file, "w", encoding="utf-8", errors="replace")
        except OSError:
            log = None
        secrets = self.command.secrets
        try:
            for raw in iter(self.process.stdout.readline, b""):
                line = redact(raw.decode("utf-8", errors="replace").rstrip("\r\n"), secrets)
                if log is not None:
                    try:
                        log.write(line + "\n")
                        log.flush()
                    except (OSError, ValueError):
                        log = None  # disk full or file gone: stop logging but keep reading
                try:
                    self._on_line(line)
                except Exception:  # noqa: BLE001 - a faulty sink must not stop the reading
                    pass  # if we stopped draining the pipe, the game would block as soon as it fills up
        finally:
            code = self.process.wait()
            if log is not None:
                try:
                    log.close()
                except OSError:
                    pass
            self._on_exit(code)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()

    @property
    def running(self) -> bool:
        return bool(self.process and self.process.poll() is None)
