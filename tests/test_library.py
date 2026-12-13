from gtnh_launcher.mc.gradle import Gradle
from gtnh_launcher.mc.library import Library, RuntimeContext, rules_allow

LINUX = RuntimeContext("linux", "x86_64")
WINDOWS = RuntimeContext("windows", "x86_64")
WIN_ARM = RuntimeContext("windows", "arm64")
MAC = RuntimeContext("osx", "arm64")


def test_gradle_parse_and_paths():
    g = Gradle.parse("com.github.GTNewHorizons:lwjgl3ify:3.1.1:forgePatches")
    assert g.filename == "lwjgl3ify-3.1.1-forgePatches.jar"
    assert g.path == "com/github/GTNewHorizons/lwjgl3ify/3.1.1/lwjgl3ify-3.1.1-forgePatches.jar"
    assert Gradle.parse("a.b:c:1.0@zip").filename == "c-1.0.zip"
    assert Gradle.parse("a:b:1").matches_name(Gradle.parse("a:b:2"))
    assert not Gradle.parse("a:b:1:x").matches_name(Gradle.parse("a:b:2"))


def test_rules_last_matching_rule_wins():
    rules = [{"action": "allow"}, {"action": "disallow", "os": {"name": "linux"}}]
    assert rules_allow(rules, WINDOWS)
    assert not rules_allow(rules, LINUX)
    assert rules_allow([], LINUX)
    only_windows = [{"action": "allow", "os": {"name": "windows"}}]
    assert rules_allow(only_windows, WINDOWS) and not rules_allow(only_windows, LINUX)


def test_arch_specific_os_names():
    arm_only = [{"action": "allow", "os": {"name": "windows-arm64"}}]
    assert rules_allow(arm_only, WIN_ARM)
    assert not rules_allow(arm_only, WINDOWS)  # x86_64 only matches the plain "windows" name
    assert rules_allow([{"action": "allow", "os": {"name": "osx"}}], MAC) is False  # arm64 mac needs "osx-arm64"
    assert rules_allow([{"action": "allow", "os": {"name": "osx-arm64"}}], MAC)


def _twitch_platform():
    return Library.from_json(
        {
            "name": "tv.twitch:twitch-platform:5.16",
            "natives": {"linux": "natives-linux", "windows": "natives-windows-${arch}", "osx": "natives-osx"},
            "rules": [{"action": "allow"}, {"action": "disallow", "os": {"name": "linux"}}],
            "extract": {"exclude": ["META-INF/"]},
            "downloads": {
                "classifiers": {
                    "natives-windows-64": {"path": "tv/twitch/twitch-platform/5.16/twitch-platform-5.16-natives-windows-64.jar",
                                           "sha1": "ab", "size": 5, "url": "https://x/win64.jar"},
                    "natives-osx": {"path": "tv/twitch/twitch-platform/5.16/twitch-platform-5.16-natives-osx.jar",
                                    "sha1": "cd", "size": 6, "url": "https://x/osx.jar"},
                }
            },
        }
    )  # fmt: skip


def test_native_library_selection():
    lib = _twitch_platform()
    assert lib.is_native()
    assert not lib.active(LINUX)  # explicitly disallowed on Linux
    assert lib.active(WINDOWS)
    assert lib.native_classifier(WINDOWS) == "natives-windows-${arch}"
    art = lib.download(WINDOWS)
    assert art and art.url == "https://x/win64.jar" and art.sha1 == "ab"
    assert lib.rel_path(WINDOWS).endswith("twitch-platform-5.16-natives-windows-64.jar")
    assert lib.native_classifier(MAC) is None  # no arm64 mac natives listed


def test_plain_library_download_forms():
    with_downloads = Library.from_json(
        {"name": "a:b:1", "downloads": {"artifact": {"path": "a/b/1/b-1.jar", "url": "https://h/b-1.jar", "sha1": "ff", "size": 9}}}
    )
    art = with_downloads.download(LINUX)
    assert (art.url, art.sha1, art.size, art.path) == ("https://h/b-1.jar", "ff", 9, "a/b/1/b-1.jar")

    maven_style = Library.from_json({"name": "org.x:y:2.0", "url": "https://repo.example/maven/"})
    assert maven_style.download(LINUX).url == "https://repo.example/maven/org/x/y/2.0/y-2.0.jar"

    default_base = Library.from_json({"name": "org.x:y:2.0"})
    assert default_base.download(LINUX).url == "https://libraries.minecraft.net/org/x/y/2.0/y-2.0.jar"

    local = Library.from_json({"name": "g:lwjgl3ify:1:forgePatches", "MMC-hint": "local"})
    assert local.is_local() and local.download(LINUX) is None
