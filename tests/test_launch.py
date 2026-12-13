"""Command building and an end-to-end run against a real JVM with a fake "Minecraft"."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest

from gtnh_launcher import launcher, paths
from gtnh_launcher.instances import read_instance
from gtnh_launcher.mc import assets as assets_mod
from gtnh_launcher.mc.assets import AssetsResult
from gtnh_launcher.mc.launch import (
    GameProcess,
    GameSettings,
    LaunchCommand,
    Session,
    build_command,
    extract_natives,
    redact,
    replace_vars,
    split_args,
)
from gtnh_launcher.mc.library import Library, RuntimeContext
from gtnh_launcher.mc.profile import load_profile
from gtnh_launcher.util import Reporter

from conftest import JVM_ARGS

LINUX = RuntimeContext("linux", "x86_64")
SESSION = Session("Steve", "0123456789abcdef0123456789abcdef", "SECRET-TOKEN", "msa")


def _command(instance, ctx=LINUX, settings=None, session=SESSION):
    profile = load_profile(instance, ctx)
    return build_command(
        profile=profile, ctx=ctx, instance_dir=instance, game_dir=instance / ".minecraft", java=Path("/opt/java/bin/java"),
        settings=settings or GameSettings(memory_min=1024, memory_max=6144), session=session,
        assets=AssetsResult(paths.assets_dir(), paths.assets_dir()), natives_dir=instance / "natives",
        launcher_name="GTNH-Launcher", launcher_version="9.9",
    )  # fmt: skip


def test_split_args_handles_quotes_and_windows_paths():
    assert split_args('-XX:+UseG1GC  "-Dfoo=a b" -Dp=C:\\Users\\x') == ["-XX:+UseG1GC", "-Dfoo=a b", "-Dp=C:\\Users\\x"]
    assert split_args("") == []


def test_split_args_groups_quotes_inside_a_word_and_keeps_empty_arguments():
    assert split_args('-Dpath="C:\\Program Files\\x" "" --name "A  B"') == ["-Dpath=C:\\Program Files\\x", "", "--name", "A  B"]


def test_redact_hides_the_token_and_the_session_id_but_not_short_values():
    token = "abcdef123456"
    line = f"Session ID is token:{token}:0123 and {token}"
    assert redact(line, [token, f"token:{token}:0123"]) == "Session ID is <hidden> and <hidden>"
    assert redact("a 0 b", ["0"]) == "a 0 b"  # the offline placeholder token must not blank out ordinary text


def _python_command(tmp_path, script, secrets=()):
    return LaunchCommand(args=[sys.executable, "-c", script], cwd=tmp_path, env=dict(os.environ), natives_dir=tmp_path, secrets=list(secrets))


def test_game_output_never_shows_the_session_id(tmp_path):
    # Minecraft 1.7.10 prints "(Session ID is token:<access token>:<uuid>)" into its own log
    command = _python_command(tmp_path, "print('Setting user: Steve'); print('(Session ID is token:SECRET-TOKEN-1:abcd)')",
                              ["SECRET-TOKEN-1", "token:SECRET-TOKEN-1:abcd"])  # fmt: skip
    lines: list[str] = []
    done = threading.Event()
    log = tmp_path / "game.log"
    GameProcess(command, lines.append, lambda _code: done.set(), log).start()
    assert done.wait(30)
    assert "Setting user: Steve" in lines and "(Session ID is <hidden>)" in lines
    assert "SECRET-TOKEN-1" not in log.read_text(encoding="utf-8")


def test_a_failing_output_sink_does_not_stall_the_game(tmp_path):
    command = _python_command(tmp_path, "for i in range(3000): print('x' * 100)")  # more than a pipe buffer holds
    done = threading.Event()

    def broken_sink(_line: str) -> None:
        raise RuntimeError("the console page is gone")

    GameProcess(command, broken_sink, lambda _code: done.set()).start()
    assert done.wait(30)  # the game must keep being drained, or it would block on a full pipe


def test_replace_vars_leaves_unknown_tokens():
    assert replace_vars("--a ${x} ${y}", {"x": "1"}) == "--a 1 ${y}"


def test_command_for_the_gtnh_pack(gtnh_instance):
    cmd = _command(gtnh_instance)
    a = cmd.args
    assert a[0] == str(Path("/opt/java/bin/java"))
    assert a[1:3] == ["-Xms1024m", "-Xmx6144m"]
    for arg in JVM_ARGS:  # the pack's own JVM arguments are passed through unchanged
        assert arg in a
    cp = a[a.index("-cp") + 1]
    assert cp.split(os.pathsep)[-1].endswith("minecraft-1.7.10-client.jar")
    main = a.index("com.gtnewhorizons.retrofuturabootstrap.MainStartOnFirstThread")
    assert a.index("-cp") < main and all(x != "-cp" for x in a[main:])
    game = a[main + 1 :]
    assert game[game.index("--username") + 1] == "Steve"
    assert game[game.index("--accessToken") + 1] == "SECRET-TOKEN"
    assert game[game.index("--assetIndex") + 1] == "1.7.10"
    assert game[game.index("--gameDir") + 1] == str(gtnh_instance / ".minecraft")
    assert game[game.index("--userType") + 1] == "msa"
    assert game[game.index("--tweakClass") + 1] == "cpw.mods.fml.common.launcher.FMLTweaker"
    assert not any("${" in x for x in game)
    assert f"-Djava.library.path={gtnh_instance / 'natives'}" in a


def test_secrets_are_hidden_in_the_log_line(gtnh_instance):
    text = _command(gtnh_instance).describe()
    assert "SECRET-TOKEN" not in text and "--accessToken <hidden>" in text


def test_user_settings_reach_the_command(gtnh_instance):
    s = GameSettings(memory_min=512, memory_max=2048, jvm_args="-XX:+UseZGC", width=1600, height=900,
                     server_host="mc.example.com", server_port=25570)  # fmt: skip
    a = _command(gtnh_instance, settings=s).args
    assert "-XX:+UseZGC" in a and "-Xmx2048m" in a
    assert a[a.index("--width") + 1 : a.index("--width") + 4] == ["1600", "--height", "900"]
    assert a[a.index("--server") + 1 : a.index("--server") + 4] == ["mc.example.com", "--port", "25570"]
    full = _command(gtnh_instance, settings=GameSettings(fullscreen=True, width=800, height=600)).args
    assert "--fullscreen" in full and "--width" not in full


def test_extract_natives_skips_meta_inf_and_rejects_escapes(tmp_path):
    jar = tmp_path / "n.jar"
    with zipfile.ZipFile(jar, "w") as zf:
        zf.writestr("META-INF/MANIFEST.MF", "x")
        zf.writestr("libfoo.so", "bin")
        zf.writestr("sub/libbar.so", "bin")
    lib = Library.from_json({"name": "a:n:1", "extract": {"exclude": ["META-INF/"]}})
    out = tmp_path / "natives"
    (out).mkdir()
    (out / "stale.so").write_text("old")
    extract_natives([(lib, jar)], out)
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == ["libfoo.so", "sub/libbar.so"]

    evil = tmp_path / "evil.jar"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape.so", "x")
    with pytest.raises(Exception, match="Unsafe"):
        extract_natives([(lib, evil)], out)


# --- end to end with a real JVM ------------------------------------------------------------------

FAKE_MAIN = """
package net.minecraft.client.main;
public class Main {
  public static void main(String[] args) throws Exception {
    System.out.println("ARGS=" + String.join("|", args));
    System.out.println("LIBPATH=" + System.getProperty("java.library.path"));
    System.out.println("LIB=" + Class.forName("fake.Lib").getMethod("hello").invoke(null));
    System.out.println("NATIVE=" + new java.io.File(System.getProperty("java.library.path"), "native.txt").exists());
    System.out.println("MAXMEM_OK=" + (Runtime.getRuntime().maxMemory() > 100L * 1024 * 1024));
    System.exit(7);
  }
}
"""
FAKE_LIB = "package fake; public class Lib { public static String hello() { return \"hi\"; } }"


def _sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


@pytest.mark.skipif(not shutil.which("javac") or not shutil.which("java"), reason="needs a JDK")
def test_full_pipeline_with_a_fake_minecraft(tmp_path, http_server, monkeypatch):
    www, base = http_server
    build = tmp_path / "build"
    (build / "net/minecraft/client/main").mkdir(parents=True)
    (build / "fake").mkdir()
    (build / "net/minecraft/client/main/Main.java").write_text(FAKE_MAIN)
    (build / "fake/Lib.java").write_text(FAKE_LIB)
    subprocess.run(["javac", "-d", str(build / "out"), *map(str, build.rglob("*.java"))], check=True)
    out = build / "out"
    client, lib, natives = www / "client.jar", www / "lib.jar", www / "natives.jar"
    with zipfile.ZipFile(client, "w") as zf:
        zf.write(out / "net/minecraft/client/main/Main.class", "net/minecraft/client/main/Main.class")
    with zipfile.ZipFile(lib, "w") as zf:
        zf.write(out / "fake/Lib.class", "fake/Lib.class")
    with zipfile.ZipFile(natives, "w") as zf:
        zf.writestr("native.txt", "x")
        zf.writestr("META-INF/junk", "x")

    asset_files = {"minecraft/lang/a.txt": b"hello", "minecraft/lang/b.txt": b"world!"}
    objects = {}
    for name, data in asset_files.items():
        digest = hashlib.sha1(data).hexdigest()
        (www / "objects" / digest[:2]).mkdir(parents=True, exist_ok=True)
        (www / "objects" / digest[:2] / digest).write_bytes(data)
        objects[name] = {"hash": digest, "size": len(data)}
    (www / "index.json").write_text(json.dumps({"objects": objects, "virtual": True}))
    monkeypatch.setattr(assets_mod, "RESOURCES_URL", f"{base}/objects/")

    ctx = RuntimeContext.host()
    inst = tmp_path / "instances" / "Fake GTNH 1.0"
    (inst / "patches").mkdir(parents=True)
    (inst / ".minecraft").mkdir()
    (inst / "mmc-pack.json").write_text(json.dumps({"formatVersion": 1, "components": [{"uid": "net.minecraft", "version": "1.7.10"}]}))
    classifier = {"linux": "natives-linux", "windows": "natives-windows", "osx": "natives-osx"}[ctx.system]
    patch = {
        "formatVersion": 1, "uid": "net.minecraft", "version": "1.7.10", "type": "release",
        "mainClass": "net.minecraft.client.main.Main",
        "minecraftArguments": "--username ${auth_player_name} --gameDir ${game_directory} --assetsDir ${assets_root} "
                              "--assetIndex ${assets_index_name} --uuid ${auth_uuid} --accessToken ${auth_access_token}",
        "assetIndex": {"id": "fake", "url": f"{base}/index.json", "sha1": _sha1(www / "index.json")},
        "mainJar": {"name": "com.mojang:minecraft:1.7.10:client",
                    "downloads": {"artifact": {"url": f"{base}/client.jar", "sha1": _sha1(client), "size": client.stat().st_size}}},
        "libraries": [
            {"name": "fake:lib:1.0", "downloads": {"artifact": {"url": f"{base}/lib.jar", "sha1": _sha1(lib), "size": lib.stat().st_size}}},
            {"name": "fake:natives:1.0", "natives": {ctx.system: classifier}, "extract": {"exclude": ["META-INF/"]},
             "downloads": {"classifiers": {classifier: {"url": f"{base}/natives.jar", "sha1": _sha1(natives), "size": natives.stat().st_size}}}},
        ],
    }  # fmt: skip
    (inst / "patches" / "net.minecraft.json").write_text(json.dumps(patch))
    (inst / "launcher.json").write_text(json.dumps({"name": "Fake GTNH 1.0", "settings": {"memory_max": 512, "memory_min": 256}}))
    instance = read_instance(inst)
    assert instance is not None

    logs: list[str] = []
    reporter = Reporter(log=logs.append)
    command = launcher.prepare_launch(instance, Session("Alex", "f" * 32, "tok", "legacy"), reporter, java=Path(shutil.which("java")))

    assert (paths.libraries_dir() / "fake/lib/1.0/lib-1.0.jar").is_file()
    assert (paths.assets_dir() / "virtual/fake/minecraft/lang/a.txt").read_bytes() == b"hello"
    assert (inst / "natives/native.txt").is_file() and not (inst / "natives/META-INF").exists()

    lines: list[str] = []
    done = threading.Event()
    exit_code: list[int] = []
    proc = launcher.start_game(command, lines.append, lambda code: (exit_code.append(code), done.set()), "fake")
    assert done.wait(60), lines
    assert exit_code == [7], lines  # the fake game exits with 7: the launcher reports it
    text = "\n".join(lines)
    assert f"ARGS=--username|Alex|--gameDir|{inst / '.minecraft'}|--assetsDir|{paths.assets_dir()}|--assetIndex|fake|--uuid|{'f' * 32}|--accessToken|tok" in text
    assert f"LIBPATH={inst / 'natives'}" in text
    assert "LIB=hi" in text and "NATIVE=true" in text and "MAXMEM_OK=true" in text
    assert not proc.running
    assert any(p.name.startswith("game-fake-") for p in paths.logs_dir().iterdir())  # game output is also logged to disk
