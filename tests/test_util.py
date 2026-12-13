"""Downloads, path safety and the asset index, with attention to damaged or hostile input."""

from __future__ import annotations

import hashlib
import http.server
import json
import re
import sys
import threading

import pytest

from gtnh_launcher import paths, util
from gtnh_launcher.mc import assets as assets_mod
from gtnh_launcher.mc.profile import AssetIndexInfo
from gtnh_launcher.util import LauncherError, Reporter, download_file, safe_join

from conftest import REQUESTS


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(util.time, "sleep", lambda _seconds: None)


def test_safe_join_keeps_paths_inside_the_root(tmp_path):
    assert safe_join(tmp_path, "a/b.txt") == tmp_path / "a" / "b.txt"
    for evil in ("../x", "a/../../x", "/etc/passwd"):
        with pytest.raises(LauncherError, match="Unsafe"):
            safe_join(tmp_path, evil)
    if sys.platform.startswith("win"):
        with pytest.raises(LauncherError, match="Unsafe"):
            safe_join(tmp_path, "C:\\Windows\\x")


def test_a_finished_but_unrenamed_download_is_accepted_and_a_stale_one_restarted(http_server, tmp_path):
    root, base = http_server
    data = b"x" * 1000
    (root / "f.bin").write_bytes(data)
    dest = tmp_path / "out" / "f.bin"
    dest.parent.mkdir()
    part = dest.with_name("f.bin.part")

    part.write_bytes(data)  # the previous run got everything but was killed before the rename
    download_file(f"{base}/f.bin", dest, Reporter())
    assert dest.read_bytes() == data and not part.exists()

    dest.unlink()
    part.write_bytes(b"y" * 1500)  # longer than what the server has now: the file changed, so start over
    download_file(f"{base}/f.bin", dest, Reporter())
    assert dest.read_bytes() == data and not part.exists()


class _CutOffHandler(http.server.BaseHTTPRequestHandler):
    """Announces the whole file but drops the connection half-way unless the client resumes with a Range request."""

    payload = bytes(range(256)) * 8

    def log_message(self, *args):
        pass

    def do_GET(self):
        rng = self.headers.get("Range")
        if rng:
            start = int(re.match(r"bytes=(\d+)-", rng).group(1))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(self.payload) - 1}/{len(self.payload)}")
            body = self.payload[start:]
        else:
            self.send_response(200)
            body = self.payload
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body if rng else body[: len(body) // 2])


def test_a_download_cut_off_half_way_is_resumed_instead_of_accepted(tmp_path):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _CutOffHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        dest = tmp_path / "pack.zip"
        download_file(f"http://127.0.0.1:{server.server_address[1]}/pack.zip", dest, Reporter())
    finally:
        server.shutdown()
        server.server_close()
    assert dest.read_bytes() == _CutOffHandler.payload  # no checksum was given: only the length check can catch this


def _asset_server(http_server, monkeypatch, names_to_data: dict[str, bytes], **index_extra):
    root, base = http_server
    objects = {}
    for name, data in names_to_data.items():
        digest = hashlib.sha1(data).hexdigest()
        (root / "objects" / digest[:2]).mkdir(parents=True, exist_ok=True)
        (root / "objects" / digest[:2] / digest).write_bytes(data)
        objects[name] = {"hash": digest, "size": len(data)}
    (root / "index.json").write_text(json.dumps({"objects": objects, **index_extra}))
    monkeypatch.setattr(assets_mod, "RESOURCES_URL", f"{base}/objects/")
    sha1 = hashlib.sha1((root / "index.json").read_bytes()).hexdigest()
    return AssetIndexInfo(id="idx", url=f"{base}/index.json", sha1=sha1)


def test_assets_shared_by_many_names_are_downloaded_once(http_server, monkeypatch):
    names = {f"minecraft/sounds/same{i}.ogg": b"identical sound" for i in range(40)}
    info = _asset_server(http_server, monkeypatch, {**names, "minecraft/lang/en.lang": b"other"})
    assets_mod.ensure_assets(info, Reporter())
    fetched = [p for p, _ in REQUESTS if p.startswith("/objects/")]
    assert len(fetched) == 2 and len(set(fetched)) == 2
    digest = hashlib.sha1(b"identical sound").hexdigest()
    assert assets_mod.object_path(digest).read_bytes() == b"identical sound"


def test_an_asset_hash_cannot_point_outside_the_objects_folder(http_server, monkeypatch):
    root, base = http_server
    (root / "index.json").write_text(json.dumps({"objects": {"a.txt": {"hash": "../../../../evil", "size": 1}}}))
    info = AssetIndexInfo(id="idx", url=f"{base}/index.json")
    with pytest.raises(LauncherError, match="Invalid asset hash"):
        assets_mod.ensure_assets(info, Reporter())
    assert not (paths.assets_dir().parent / "evil").exists()


def test_reconstructed_asset_names_cannot_escape_the_target_folder(http_server, monkeypatch):
    info = _asset_server(http_server, monkeypatch, {"../../escaped.txt": b"x"}, virtual=True)
    with pytest.raises(LauncherError, match="Unsafe"):
        assets_mod.ensure_assets(info, Reporter())
    assert not (paths.assets_dir() / "escaped.txt").exists()
    assert not (paths.assets_dir().parent / "escaped.txt").exists()
