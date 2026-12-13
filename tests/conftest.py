"""Shared test helpers: isolated data dir, a GTNH-like instance built from the real lwjgl3ify component files,
and a small threaded HTTP server."""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import threading
import zipfile
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
LWJGL_VERSION = "3.3.3"
LWJGL3IFY_VERSION = "3.1.1"
JVM_ARGS = [
    "-Dfile.encoding=UTF-8",
    "-Djava.system.class.loader=com.gtnewhorizons.retrofuturabootstrap.RfbSystemClassLoader",
    "--enable-native-access",
    "ALL-UNNAMED",
    "--add-opens",
    "java.base/java.lang=ALL-UNNAMED",
    "--add-opens",
    "java.base/jdk.internal.loader=ALL-UNNAMED",
]


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own data directory and never touches the real network unless it opts in."""
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.json").write_text('{"check_updates": false}')
    monkeypatch.setenv("GTNH_LAUNCHER_HOME", str(home))
    monkeypatch.setenv("GTNH_LANG", "en")
    dead = "http://127.0.0.1:9/none"  # connection refused at once
    for var in ("GTNH_MANIFEST_URL", "GTNH_DAILY_URL", "GTNH_META_URL"):
        monkeypatch.setenv(var, dead)
    from gtnh_launcher import i18n

    i18n.set_language("en")
    return home


def lwjgl3_libraries(version: str = LWJGL_VERSION) -> list[dict]:
    """Same shape as the file lwjgl3ify's build generates (one entry per binding and native platform)."""
    bindings = [
        ("lwjgl", True), ("lwjgl-freetype", True), ("lwjgl-harfbuzz", False), ("lwjgl-jemalloc", True),
        ("lwjgl-nuklear", True), ("lwjgl-openal", True), ("lwjgl-opengl", True), ("lwjgl-sdl", True),
        ("lwjgl-shaderc", True), ("lwjgl-spng", True), ("lwjgl-spvc", True), ("lwjgl-stb", True),
        ("lwjgl-tinyfd", True), ("lwjgl-zstd", True),
    ]  # fmt: skip
    platforms = {
        "freebsd": ["freebsd"], "linux-arm32": ["linux-arm32"], "linux-arm64": ["linux-arm64"],
        "linux-ppc64le": ["linux-ppc64le"], "linux": ["linux"], "macos-arm64": ["osx", "osx-arm64"],
        "macos": ["osx"], "windows-arm64": ["windows", "windows-arm64"], "windows-x86": ["windows"],
        "windows": ["windows"],
    }  # fmt: skip
    libs = []
    for artifact, has_natives in bindings:
        libs.append(_lwjgl_entry(artifact, "", version, []))
        if has_natives:
            for platform, os_names in platforms.items():
                rules = [{"action": "allow", "os": {"name": n}} for n in os_names]
                libs.append(_lwjgl_entry(artifact, f"natives-{platform}", version, rules))
    return libs


def _lwjgl_entry(artifact: str, classifier: str, version: str, rules: list) -> dict:
    dash = f"-{classifier}" if classifier else ""
    entry = {
        "downloads": {
            "artifact": {
                "sha1": "0" * 40,
                "size": 1000,
                "url": f"https://repo1.maven.org/maven2/org/lwjgl/{artifact}/{version}/{artifact}-{version}{dash}.jar",
            }
        },
        "name": f"org.lwjgl:{artifact}{dash}:{version}",
    }
    if rules:
        entry["rules"] = rules
    return entry


def write_gtnh_instance(root: Path, name: str = "GT New Horizons 2.8.4") -> Path:
    """A Java 17+ GTNH pack as shipped: mmc-pack.json, patches/*.json, libraries/ and an empty .minecraft."""
    inst = root / name
    (inst / "patches").mkdir(parents=True)
    (inst / "libraries").mkdir()
    (inst / ".minecraft" / "mods").mkdir(parents=True)
    fill = {
        "${lwjglVersion}": LWJGL_VERSION,
        "${version}": LWJGL3IFY_VERSION,
        "${jvmArgs}": ", ".join(json.dumps(a) for a in JVM_ARGS),
    }

    def render(text: str) -> str:
        for key, value in fill.items():
            text = text.replace(key, value)
        return text

    src = FIXTURES / "lwjgl3ify"
    (inst / "mmc-pack.json").write_text(render((src / "mmc-pack.json.in").read_text()))
    for patch in ("me.eigenraven.lwjgl3ify.forgepatches", "me.eigenraven.lwjgl3ify.launchargs"):
        (inst / "patches" / f"{patch}.json").write_text(render((src / f"{patch}.json.in").read_text()))
    for patch in ("net.minecraft", "net.minecraftforge"):
        (inst / "patches" / f"{patch}.json").write_text(render((src / f"{patch}.json").read_text()))
    lwjgl = {
        "conflicts": [{"uid": "org.lwjgl"}], "formatVersion": 1, "libraries": lwjgl3_libraries(),
        "name": "LWJGL 3", "order": -1, "type": "release", "uid": "org.lwjgl3", "version": LWJGL_VERSION,
        "volatile": True,
    }  # fmt: skip
    (inst / "patches" / "org.lwjgl3.json").write_text(json.dumps(lwjgl))
    jar = inst / "libraries" / f"lwjgl3ify-{LWJGL3IFY_VERSION}-forgePatches.jar"
    with zipfile.ZipFile(jar, "w") as zf:
        zf.writestr("META-INF/lwjgl3ify-forgePatches-version.txt", LWJGL3IFY_VERSION)
    (inst / "instance.cfg").write_text(f"InstanceType=OneSix\nname={name}\n")
    return inst


@pytest.fixture
def gtnh_instance(tmp_path) -> Path:
    return write_gtnh_instance(tmp_path / "instances")


REQUESTS: list[tuple[str, str]] = []  # (path, Range header) of every request the test server received


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    """Static files with HTTP Range support (needed to list a remote zip without downloading it)."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        REQUESTS.append((self.path, self.headers.get("Range") or ""))
        path = Path(self.translate_path(self.path))
        if not path.is_file():
            self.send_error(404)
            return
        data = path.read_bytes()
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else len(data) - 1
            if start >= len(data):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{len(data)}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            end = min(end, len(data) - 1)
            chunk = data[start : end + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        else:
            chunk = data
            self.send_response(200)
        self.send_header("Content-Length", str(len(chunk)))
        self.end_headers()
        self.wfile.write(chunk)


@pytest.fixture
def http_server(tmp_path):
    """Serve a directory over HTTP on a random port: yields (root_dir, base_url)."""
    REQUESTS.clear()
    root = tmp_path / "www"
    root.mkdir()
    handler = functools.partial(RangeHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield root, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def make_pack(path: Path, version: str, mods: list[str], modern: bool = True) -> None:
    """Zip shaped like the official MultiMC/Prism release (instance root folder + .minecraft)."""
    root = f"GT New Horizons {version}"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            f"{root}/instance.cfg",
            f"[General]\nInstanceType=OneSix\nname=GT New Horizons {version}\nOverrideMemory=true\nMaxMemAlloc=6144\n",
        )
        components = [{"uid": "net.minecraft", "version": "1.7.10"}]
        if modern:
            components.insert(0, {"uid": "org.lwjgl3"})
            zf.writestr(f"{root}/patches/net.minecraft.json", '{"compatibleJavaMajors":[17,21,25]}')
        zf.writestr(f"{root}/mmc-pack.json", json.dumps({"components": components, "formatVersion": 1}))
        info = zipfile.ZipInfo(f"{root}/.minecraft/run.sh")
        info.external_attr = 0o755 << 16
        zf.writestr(info, "#!/bin/sh\n")
        zf.writestr(f"{root}/.minecraft/config/GregTech/Pollution.cfg", f"default-{version}")
        zf.writestr(f"{root}/.minecraft/config/tectech.cfg", f"default-{version}")
        for m in mods:
            zf.writestr(f"{root}/.minecraft/mods/{m}", "jar")


def names(libs) -> list[str]:
    return [str(lib.name) for lib in libs]


def strip_comments(text: str) -> str:
    return re.sub(r"//.*", "", text)


os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
