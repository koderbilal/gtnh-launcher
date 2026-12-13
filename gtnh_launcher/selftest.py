"""`selftest`: checks that a build (source checkout or PyInstaller bundle) has everything it needs, offline."""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Callable


def _assets() -> str:
    from PIL import Image

    from .ui import render

    sizes = []
    for name in ("background.jpg", "logo.png"):
        path = render.asset(name)
        with Image.open(path) as img:
            sizes.append(f"{name} {img.width}x{img.height}")
    return ", ".join(sizes)


def _tls() -> str:
    import ssl

    import certifi

    ssl.create_default_context(cafile=certifi.where())
    return "certifi bundle loads"


def _launch_pipeline() -> str:
    """Resolve a tiny MultiMC-style instance and build a command line, all inside a temporary data folder."""
    from . import instances, paths
    from .mc import assets as assets_mod
    from .mc.launch import GameSettings, Session, build_command, extract_natives
    from .mc.library import RuntimeContext
    from .mc.profile import load_profile

    old = os.environ.get("GTNH_LAUNCHER_HOME")
    with tempfile.TemporaryDirectory(prefix="gtnh-selftest-") as tmp:
        os.environ["GTNH_LAUNCHER_HOME"] = tmp
        try:
            inst_dir = paths.instances_dir() / "selftest"
            (inst_dir / "patches").mkdir(parents=True)
            (inst_dir / "mmc-pack.json").write_text(json.dumps({"formatVersion": 1, "components": [{"uid": "net.minecraft", "version": "1.7.10"}]}))
            (inst_dir / "patches" / "net.minecraft.json").write_text(
                json.dumps(
                    {
                        "uid": "net.minecraft", "version": "1.7.10", "mainClass": "net.minecraft.client.main.Main",
                        "minecraftArguments": "--username ${auth_player_name} --version ${version_name}",
                        "assetIndex": {"id": "1.7.10", "url": "https://example.invalid/1.7.10.json"},
                        "libraries": [{"name": "a:b:1"}],
                    }
                )
            )  # fmt: skip
            inst = instances.read_instance(inst_dir)
            assert inst is not None
            ctx = RuntimeContext.host()
            profile = load_profile(inst_dir, ctx)
            command = build_command(
                profile=profile, ctx=ctx, instance_dir=inst_dir, game_dir=inst.game_dir, java=Path("java"),
                settings=GameSettings(), session=Session("Selftest", "0" * 32),
                assets=assets_mod.AssetsResult(paths.assets_dir(), paths.assets_dir()), natives_dir=inst_dir / "natives",
                launcher_name="selftest", launcher_version="0",
            )  # fmt: skip
            assert "net.minecraft.client.main.Main" in command.args and "Selftest" in command.args
            jar = Path(tmp) / "n.jar"
            with zipfile.ZipFile(jar, "w") as zf:
                zf.writestr("native.bin", "x")
            from .mc.library import Library

            extract_natives([(Library.from_json({"name": "a:n:1"}), jar)], Path(tmp) / "natives")
            assert (Path(tmp) / "natives" / "native.bin").is_file()
        finally:
            if old is None:
                os.environ.pop("GTNH_LAUNCHER_HOME", None)
            else:
                os.environ["GTNH_LAUNCHER_HOME"] = old
    return f"{ctx.classifier}, {len(command.args)} arguments"


def _tk() -> str:
    import tkinter as tk

    from PIL import ImageTk

    from .ui import render

    try:
        root = tk.Tk()
    except tk.TclError:
        return "skipped (no display)"
    try:
        photo = ImageTk.PhotoImage(render.load_background(320, 180))
        assert photo.width() == 320
    finally:
        root.destroy()
    return f"Tk {tk.TkVersion}"


def run() -> int:
    from . import __version__

    print(f"GTNH Launcher {__version__}")
    checks: list[tuple[str, Callable[[], str]]] = [("assets", _assets), ("tls", _tls), ("launch pipeline", _launch_pipeline), ("tk", _tk)]
    failures = 0
    for name, check in checks:
        try:
            print(f"ok    {name}: {check()}")
        except Exception as e:  # noqa: BLE001 - report every problem, not just the first
            failures += 1
            print(f"FAIL  {name}: {type(e).__name__}: {e}")
    return 1 if failures else 0
