"""Version lists, Java management, instance install and the update (migration) flow."""

from __future__ import annotations

import hashlib
import json
import stat
import sys
from pathlib import Path

import pytest

from gtnh_launcher import instances, javas, launcher, paths
from gtnh_launcher.archive import extract_zip
from gtnh_launcher.cfg import read_cfg, update_cfg
from gtnh_launcher.packlist import remote_mod_files
from gtnh_launcher.update import MigrationOptions, detect_user_mods, find_user_mods, update_instance
from gtnh_launcher.util import Cancelled, LauncherError, Reporter
from gtnh_launcher.versions import fetch_versions, parse_daily_releases, parse_manifest, upgrade_skips_major

from conftest import FIXTURES, make_pack


def test_cfg_roundtrip_keeps_other_sections(tmp_path):
    p = tmp_path / "instance.cfg"
    p.write_text("[General]\nname=Old\nJavaVersion=17\nkeep=1\n\n[Other]\nx=2\n")
    update_cfg(p, {"name": "New, Name", "JavaPath": "C:/Java/bin/javaw.exe"}, remove=["JavaVersion"])
    cfg = read_cfg(p)
    assert cfg["name"] == "New, Name" and cfg["JavaPath"] == "C:/Java/bin/javaw.exe"
    assert "JavaVersion" not in cfg and cfg["keep"] == "1" and cfg["x"] == "2"
    assert "[Other]" in p.read_text()


def test_manifest_parsing_and_java_recommendations():
    versions = {v.id: v for v in parse_manifest(json.loads((FIXTURES / "versions.json").read_text()))}
    v = versions["2.9.2"]
    assert v.is_stable and v.modern_url.endswith("GT_New_Horizons_2.9.2_Java_17-26.zip")
    assert v.recommended_majors("modern") == [26, 25, 21, 17]
    assert v.recommended_majors("java8") == [8]
    assert not versions["2.9.0-RC-2"].is_stable
    assert versions["2.9.2"].changelog_url.startswith("https://github.com/GTNewHorizons/")


def test_daily_release_parsing():
    base = "https://github.com/GTNewHorizons/GTNH-Daily-Builds/releases/download/daily-2026-12-02%2B867"

    def release(tag, published, names):
        return {
            "tag_name": tag, "name": f"GTNH {tag}", "published_at": published, "html_url": f"https://example/{tag}",
            "assets": [{"name": n, "browser_download_url": f"{base}/{n}"} for n in names],
        }  # fmt: skip

    full = [
        "GTNH-daily-2026-12-02+867-mmcprism-java17-26.zip",
        "GTNH-daily-2026-12-02+867-mmcprism-java8.zip",
        "GTNH-daily-2026-12-02+867-server-java17-26.zip",
    ]
    data = [
        release("daily-2026-12-01+866", "2026-12-01T10:00:00Z", full),
        release("daily-2026-12-02+867", "2026-12-02T20:55:37Z", full),
        release("daily-no-pack", "2026-12-03T00:00:00Z", ["only-server.zip"]),
    ]
    versions = parse_daily_releases(data)
    assert [v.id for v in versions] == ["daily-2026-12-02+867", "daily-2026-12-01+866"]
    v = versions[0]
    assert v.is_daily and v.channel == "daily" and v.max_java == 26
    assert v.modern_url.endswith("mmcprism-java17-26.zip") and v.java8_url.endswith("mmcprism-java8.zip")


def test_upgrade_skip_detection():
    assert upgrade_skips_major("2.6.1", "2.8.0")
    assert not upgrade_skips_major("2.7.4", "2.8.0")
    assert not upgrade_skips_major(None, "2.8.0")


def test_default_java_major():
    assert launcher.default_java_major([26, 25, 24, 17]) == 25
    assert launcher.default_java_major([21, 20, 19, 18, 17]) == 21
    assert launcher.default_java_major([8]) == 8
    assert launcher.default_java_major([]) == 25


def test_java_catalogue_parsers():
    adoptium = [{
        "timestamp": "2026-07-28T10:00:00Z",
        "version_data": {"major": 26, "minor": 0, "security": 2, "build": 10},
        "binaries": [{"image_type": "jre", "package": {"name": "x.tar.gz", "link": "http://x", "checksum": "ab", "size": 1}}],
    }]  # fmt: skip
    b = javas.parse_adoptium(adoptium, 26)[0]
    assert b.name == "eclipse_temurin_jre26.0.2+10" and b.released == "28.07.2026"
    mojang = {"linux": {"java-runtime-epsilon": [{"manifest": {"url": "http://m", "sha1": "x", "size": 1},
                                                  "version": {"name": "25.0.1.8.1", "released": "2025-12-10T00:00:00Z"}}]}}  # fmt: skip
    assert [(x.name, x.major) for x in javas.parse_mojang(mojang, "linux")] == [("java-runtime-epsilon", 25)]


def test_mojang_runtime_install(http_server, tmp_path):
    root, base = http_server
    blob = b"#!/bin/sh\necho hi\n"
    (root / "java.bin").write_bytes(blob)
    exe_name = javas.java_exe_name()  # a Windows runtime ships bin/javaw.exe, not bin/java
    manifest = {"files": {
        "bin": {"type": "directory"},
        f"bin/{exe_name}": {"type": "file", "executable": True,
                            "downloads": {"raw": {"url": f"{base}/java.bin", "sha1": hashlib.sha1(blob).hexdigest(), "size": len(blob)}}},
    }}  # fmt: skip
    (root / "manifest.json").write_text(json.dumps(manifest))
    build = javas.JavaBuild(vendor="mojang", major=25, version="25.0.1", name="java-runtime-epsilon",
                            url=f"{base}/manifest.json", archive="mojang")  # fmt: skip
    exe = javas.install_java(build, tmp_path / "java", Reporter())
    assert exe.read_bytes() == blob
    assert javas.installed_javas(tmp_path / "java")[0][0] == "java-runtime-epsilon"


def _fake_java(jdir: Path, name: str, version: str) -> Path:
    exe = jdir / name / "bin" / "java"
    exe.parent.mkdir(parents=True)
    exe.write_text(f'#!/bin/sh\necho \'openjdk version "{version}" 2024-01-16\' >&2\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


@pytest.mark.skipif(sys.platform.startswith("win"), reason="fake java is a shell script")
def test_detect_and_ensure_java(tmp_path, monkeypatch):
    jdir = tmp_path / "java"
    _fake_java(jdir, "temurin-21", "21.0.2")
    _fake_java(jdir, "temurin-25", "25.0.1")
    (jdir / "junk").mkdir()
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setenv("PATH", "/nonexistent")
    found = javas.detect_system_javas(jdir)
    assert [(j.major, j.version) for j in found if j.exe.is_relative_to(jdir)] == [(25, "25.0.1"), (21, "21.0.2")]
    assert javas.ensure_java(jdir, 21, Reporter()) == jdir / "temurin-21" / "bin" / "java"


# --- install / update flow ---------------------------------------------------------------------


def _manifest(base, ids):
    return {
        vid: {
            "title": "Stable release", "releaseDate": "2026/01/01", "maxJavaVersion": 25,
            "mmc": {"java8Url": f"{base}/Multi_mc_downloads/{vid}_8.zip", "java17_2XUrl": f"{base}/Multi_mc_downloads/{vid}.zip"},
        }
        for vid in ids
    }  # fmt: skip


@pytest.fixture
def pack_server(http_server, monkeypatch):
    root, base = http_server
    (root / "Multi_mc_downloads").mkdir()
    make_pack(root / "Multi_mc_downloads" / "2.8.0.zip", "2.8.0", ["gregtech-5.09.1.jar", "NotEnoughItems-2.0.jar", "oldmod-1.0.jar"])
    make_pack(root / "Multi_mc_downloads" / "2.9.0.zip", "2.9.0", ["gregtech-5.09.2.jar", "NotEnoughItems-2.1.jar"])
    (root / "versions.json").write_text(json.dumps(_manifest(base, ["2.9.0", "2.8.0"])))
    monkeypatch.setenv("GTNH_MANIFEST_URL", f"{base}/versions.json")
    return fetch_versions()


def test_install_creates_a_launchable_instance(pack_server):
    version = next(v for v in pack_server if v.id == "2.8.0")
    inst = instances.install_instance(version, "modern", "GT New Horizons 2.8.0", Reporter())
    assert inst.path.parent == paths.instances_dir() and inst.version == "2.8.0" and inst.variant == "modern"
    assert read_cfg(inst.path / "instance.cfg")["name"] == "GT New Horizons 2.8.0"
    assert (inst.game_dir / "run.sh").stat().st_mode & 0o111 or sys.platform.startswith("win")
    assert [i.id for i in instances.list_instances()] == ["GT New Horizons 2.8.0"]
    assert not (paths.instances_dir() / ".staging").exists()
    again = instances.install_instance(version, "modern", "GT New Horizons 2.8.0", Reporter())
    assert again.id == "GT New Horizons 2.8.0 (2)"  # never overwrites an existing instance
    inst.save_settings(memory_max=8192, jvm_args="-XX:+UseG1GC")
    reread = instances.get_instance(inst.id)
    assert reread.memory_max == 8192 and reread.settings["jvm_args"] == "-XX:+UseG1GC" and reread.version == "2.8.0"


def test_update_migrates_user_data_and_leaves_the_old_instance_alone(pack_server):
    versions = pack_server
    old_v = next(v for v in versions if v.id == "2.8.0")
    new_v = next(v for v in versions if v.id == "2.9.0")
    old = instances.install_instance(old_v, "modern", "GT New Horizons 2.8.0", Reporter())

    mc = old.game_dir  # the player plays: worlds, settings, a customised config and an extra mod
    (mc / "saves" / "World1").mkdir(parents=True)
    (mc / "saves" / "World1" / "level.dat").write_text("world")
    (mc / "options.txt").write_text("fov:90")
    (mc / "config" / "GregTech" / "Pollution.cfg").write_text("pollution=false")
    (mc / "config" / "tectech.cfg").write_text("tesla=false")
    (mc / "mods" / "worldedit-1.2.jar").write_text("we")
    (mc / "mods" / "NotEnoughItems-9.9.jar").write_text("renamed version of a stock mod")
    old.save_settings(memory_max=7168, jvm_args="-Xss2m")

    mods, known = detect_user_mods(old.path, versions, "2.8.0", new_v, "modern")
    assert known and mods == ["worldedit-1.2.jar"]
    assert remote_mod_files(new_v.url_for("modern")) == {"gregtech-5.09.2.jar", "NotEnoughItems-2.1.jar"}

    opts = MigrationOptions(optional={"pollution"}, extra_mods=mods, copy_memory=True, copy_jvm_args=True)
    new = update_instance(old.path, new_v, "modern", "GT New Horizons 2.9.0", opts, Reporter())
    nmc = new.game_dir
    assert (nmc / "saves" / "World1" / "level.dat").read_text() == "world"
    assert (nmc / "options.txt").read_text() == "fov:90"
    assert (nmc / "config" / "GregTech" / "Pollution.cfg").read_text() == "pollution=false"  # opted in
    assert (nmc / "config" / "tectech.cfg").read_text() == "default-2.9.0"  # not opted in
    assert (nmc / "mods" / "worldedit-1.2.jar").exists()
    assert not (nmc / "mods" / "NotEnoughItems-9.9.jar").exists() and (nmc / "mods" / "gregtech-5.09.2.jar").exists()
    reread = instances.get_instance(new.id)
    assert reread.memory_max == 7168 and reread.settings["jvm_args"] == "-Xss2m"
    assert (mc / "saves" / "World1" / "level.dat").exists()  # the old instance is untouched


def test_update_from_a_prism_instance_reads_its_memory_settings(pack_server, tmp_path):
    new_v = next(v for v in pack_server if v.id == "2.9.0")
    prism = tmp_path / "prism" / "GTNH old"
    (prism / ".minecraft" / "saves" / "W").mkdir(parents=True)
    (prism / ".minecraft" / "saves" / "W" / "level.dat").write_text("w")
    (prism / "instance.cfg").write_text("[General]\nname=GTNH old\nOverrideMemory=true\nMaxMemAlloc=9000\nMinMemAlloc=2000\n")
    new = update_instance(prism, new_v, "modern", "Moved", MigrationOptions(copy_memory=True), Reporter())
    assert (new.game_dir / "saves" / "W" / "level.dat").read_text() == "w"
    assert (instances.get_instance(new.id).memory_max, instances.get_instance(new.id).memory_min) == (9000, 2000)


def test_find_user_mods_without_stock_list_returns_everything(tmp_path):
    mods = tmp_path / ".minecraft" / "mods"
    mods.mkdir(parents=True)
    (mods / "a-1.jar").write_text("")
    assert find_user_mods(tmp_path / ".minecraft", None) == ["a-1.jar"]


def _two_instances(versions):
    old_v = next(v for v in versions if v.id == "2.8.0")
    new_v = next(v for v in versions if v.id == "2.9.0")
    return instances.install_instance(old_v, "modern", "GT New Horizons 2.8.0", Reporter()), new_v


def test_user_mods_are_not_guessed_when_the_old_packs_mod_list_is_unreadable(pack_server, http_server):
    old, new_v = _two_instances(pack_server)
    (old.game_dir / "mods" / "worldedit-1.2.jar").write_text("we")
    (http_server[0] / "Multi_mc_downloads" / "2.8.0.zip").unlink()  # the old pack can no longer be listed
    mods, known = detect_user_mods(old.path, pack_server, "2.8.0", new_v, "modern")
    # Judging by the new pack alone would call every mod of the old version "yours": offer them all instead
    assert not known and {"worldedit-1.2.jar", "oldmod-1.0.jar"} <= set(mods)


def test_the_old_packs_stock_list_comes_from_the_variant_it_was_installed_with(pack_server, http_server):
    old, new_v = _two_instances(pack_server)
    make_pack(http_server[0] / "Multi_mc_downloads" / "2.8.0_8.zip", "2.8.0", ["gregtech-5.09.1.jar", "java8only-1.0.jar"], modern=False)
    (old.game_dir / "mods" / "java8only-1.0.jar").write_text("")
    (old.game_dir / "mods" / "worldedit-1.2.jar").write_text("")
    mods, known = detect_user_mods(old.path, pack_server, "2.8.0", new_v, "modern", old_variant="java8")
    assert known and "java8only-1.0.jar" not in mods and "worldedit-1.2.jar" in mods


def test_cancelling_the_migration_removes_the_new_instance_and_keeps_the_old_one(pack_server):
    old, new_v = _two_instances(pack_server)
    for n in range(3):
        (old.game_dir / "saves" / "W").mkdir(parents=True, exist_ok=True)
        (old.game_dir / "saves" / "W" / f"r{n}.mca").write_text("region")
    reporter = Reporter(progress=lambda label, frac: frac and "Migrating" in label and reporter.cancel_event.set())
    with pytest.raises(Cancelled):
        update_instance(old.path, new_v, "modern", "GT New Horizons 2.9.0", MigrationOptions(), reporter)
    assert [i.id for i in instances.list_instances()] == [old.id]  # no half-migrated copy is left behind
    assert len(list((old.game_dir / "saves" / "W").iterdir())) == 3


def test_world_folders_that_are_symbolic_links_are_copied_as_real_folders(pack_server, tmp_path):
    if sys.platform.startswith("win"):
        pytest.skip("creating symbolic links needs a privilege on Windows")
    old, new_v = _two_instances(pack_server)
    elsewhere = tmp_path / "big-disk" / "worlds"
    (elsewhere / "W").mkdir(parents=True)
    (elsewhere / "W" / "level.dat").write_text("world")
    (elsewhere / "W" / "loop").symlink_to(elsewhere)  # a link back to its own parent must not run forever
    (old.game_dir / "saves").symlink_to(elsewhere, target_is_directory=True)
    new = update_instance(old.path, new_v, "modern", "GT New Horizons 2.9.0", MigrationOptions(), Reporter())
    copied = new.game_dir / "saves" / "W" / "level.dat"
    assert copied.read_text() == "world" and not copied.parent.is_symlink() and not (new.game_dir / "saves").is_symlink()


def test_a_zip_that_is_not_a_pack_is_rejected(tmp_path):
    import zipfile

    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("hello.txt", "x")
    with pytest.raises(LauncherError):
        instances.install_from_zip(bad, "X", Reporter())
    assert not list(paths.instances_dir().iterdir())


@pytest.mark.skipif(sys.platform.startswith("win"), reason="zip symbolic links are only applied on POSIX")
def test_a_zip_symlink_cannot_point_outside_the_folder_it_is_extracted_to(tmp_path):
    import zipfile

    def link(name):
        info = zipfile.ZipInfo(name)
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        return info

    inside = tmp_path / "inside.zip"
    with zipfile.ZipFile(inside, "w") as zf:
        zf.writestr("pack/mods/a.jar", "x")
        zf.writestr(link("pack/mods-link"), "mods")
    extract_zip(inside, tmp_path / "ok", Reporter(), prefix="pack")
    assert (tmp_path / "ok" / "mods-link").is_symlink() and (tmp_path / "ok" / "mods-link" / "a.jar").read_text() == "x"

    outside = tmp_path / "outside.zip"
    with zipfile.ZipFile(outside, "w") as zf:
        zf.writestr(link("pack/saves"), "../../elsewhere")  # a later entry could then be written through the link
        zf.writestr("pack/saves/level.dat", "x")
    with pytest.raises(LauncherError, match="Unsafe symlink"):
        extract_zip(outside, tmp_path / "bad", Reporter(), prefix="pack")
    assert not (tmp_path / "bad" / "saves").is_symlink() and not (tmp_path / "elsewhere").exists()
