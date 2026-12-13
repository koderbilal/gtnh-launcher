import json

import pytest

from gtnh_launcher import paths
from gtnh_launcher.mc.library import Library, RuntimeContext
from gtnh_launcher.mc.profile import load_profile
from gtnh_launcher.util import LauncherError

from conftest import JVM_ARGS, LWJGL3IFY_VERSION, names

LINUX = RuntimeContext("linux", "x86_64")
WINDOWS = RuntimeContext("windows", "x86_64")


def test_components_are_merged_in_pack_order(gtnh_instance):
    p = load_profile(gtnh_instance, LINUX)
    assert [c.uid for c in p.components] == [
        "org.lwjgl3", "net.minecraft", "me.eigenraven.lwjgl3ify.forgepatches", "net.minecraftforge",
        "me.eigenraven.lwjgl3ify.launchargs",
    ]  # fmt: skip
    assert all(c.source == "patch" for c in p.components)
    assert p.minecraft_version == "1.7.10"
    # the last component that names a main class wins: the lwjgl3ify "launch args" component
    assert p.main_class == "com.gtnewhorizons.retrofuturabootstrap.MainStartOnFirstThread"
    assert p.tweakers == ["cpw.mods.fml.common.launcher.FMLTweaker"]
    assert p.jvm_args == JVM_ARGS
    assert "FirstThreadOnMacOS" in p.traits
    assert p.asset_index and p.asset_index.id == "1.7.10"
    assert p.compatible_java_majors == [17, 21, 25, 26]
    assert "--assetIndex ${assets_index_name}" in p.minecraft_arguments


def test_newer_library_replaces_older_one(gtnh_instance):
    p = load_profile(gtnh_instance, LINUX)
    guavas = [n for n in names(p.libraries) if n.startswith("com.google.guava:guava:")]
    assert guavas == ["com.google.guava:guava:17.0"]  # Minecraft ships 15.0, Forge needs 17.0


def test_only_natives_for_this_system_are_kept(gtnh_instance):
    linux = names(load_profile(gtnh_instance, LINUX).libraries)
    assert "org.lwjgl:lwjgl-natives-linux:3.3.3" in linux
    assert not any("natives-windows" in n or "natives-macos" in n for n in linux)
    windows = names(load_profile(gtnh_instance, WINDOWS).libraries)
    assert "org.lwjgl:lwjgl-natives-windows:3.3.3" in windows
    assert not any("natives-linux" in n for n in windows)


def test_old_style_natives_are_extracted_separately(gtnh_instance):
    p = load_profile(gtnh_instance, LINUX)
    native = names(p.native_libraries)
    assert "net.java.jinput:jinput-platform:2.0.5" in native
    assert "tv.twitch:twitch-platform:5.16" not in native  # disallowed on Linux
    assert "net.java.jinput:jinput-platform:2.0.5" not in names(p.libraries)
    win = names(load_profile(gtnh_instance, WINDOWS).native_libraries)
    assert "tv.twitch:twitch-platform:5.16" in win and "tv.twitch:twitch-external-platform:4.5" in win


def test_classpath_layout(gtnh_instance):
    p = load_profile(gtnh_instance, LINUX)
    cp = p.classpath(gtnh_instance, LINUX)
    assert cp[-1].name == "minecraft-1.7.10-client.jar"  # the game jar comes last
    assert cp[-1].parent == paths.libraries_dir() / "com" / "mojang" / "minecraft" / "1.7.10"
    local = [f for f in cp if f.name.endswith("forgePatches.jar")]
    assert local == [gtnh_instance / "libraries" / f"lwjgl3ify-{LWJGL3IFY_VERSION}-forgePatches.jar"]
    assert any(f.name == "forge-1.7.10-10.13.4.1614-1.7.10-universal.jar" for f in cp)
    assert len({str(f) for f in cp}) == len(cp)


def test_maven_files_are_downloaded_but_stay_off_the_classpath(gtnh_instance):
    patch = gtnh_instance / "patches" / "net.minecraftforge.json"
    data = json.loads(patch.read_text())
    data["mavenFiles"] = [{"name": "org.example:extra:1.0", "downloads": {"artifact": {"url": "https://x/extra-1.0.jar", "sha1": "0" * 40, "size": 1}}}]
    patch.write_text(json.dumps(data))
    p = load_profile(gtnh_instance, LINUX)
    assert "org.example:extra:1.0" in names(p.all_libraries())
    assert not any(f.name == "extra-1.0.jar" for f in p.classpath(gtnh_instance, LINUX))


def test_a_library_name_cannot_point_outside_the_libraries_folder(gtnh_instance):
    p = load_profile(gtnh_instance, LINUX)
    evil = Library.from_json({"name": "../../../evil:x:1"})
    with pytest.raises(LauncherError, match="Unsafe"):
        p.library_path(evil, gtnh_instance, LINUX)


def test_missing_pack_file_is_a_clear_error(tmp_path):
    with pytest.raises(LauncherError, match="mmc-pack.json"):
        load_profile(tmp_path, LINUX)


def test_components_without_patch_come_from_the_meta_server(tmp_path, monkeypatch):
    # Java 8 packs ship only mmc-pack.json: the component files are fetched from the meta server and cached.
    monkeypatch.delenv("GTNH_META_URL")  # the default test environment points it at a dead address
    inst = tmp_path / "j8"
    inst.mkdir()
    (inst / "mmc-pack.json").write_text(
        '{"formatVersion": 1, "components": [{"uid": "net.minecraft", "version": "1.7.10"}]}'
    )
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return {
            "uid": "net.minecraft", "version": "1.7.10", "mainClass": "net.minecraft.client.main.Main",
            "minecraftArguments": "--username ${auth_player_name}",
            "assetIndex": {"id": "1.7.10", "url": "https://x/i.json"},
            "libraries": [{"name": "a:b:1"}],
        }  # fmt: skip

    p = load_profile(inst, LINUX, fetch=fake_fetch)
    assert fetched == ["https://meta.prismlauncher.org/v1/net.minecraft/1.7.10.json"]
    assert p.components[0].source == "meta" and names(p.libraries) == ["a:b:1"]
    load_profile(inst, LINUX, fetch=lambda url: pytest.fail("second load must use the cache"))
