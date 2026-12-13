import json
import socket
import threading
import zipfile

from gtnh_launcher import server_status, updatecheck
from gtnh_launcher.modlist import scan_mods
from gtnh_launcher.server_status import _varint


def _fake_server(payload: dict):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    seen = {}

    def run():
        conn, _ = srv.accept()
        with conn:
            conn.settimeout(3)
            data = b""
            while not data.endswith(b"\x01\x00"):
                data += conn.recv(1024)
            seen["request"] = data
            body = json.dumps(payload).encode()
            packet = b"\x00" + _varint(len(body)) + body
            conn.sendall(_varint(len(packet)) + packet)

    threading.Thread(target=run, daemon=True).start()
    return srv, seen


def test_ping_reads_the_player_count():
    srv, seen = _fake_server(
        {"version": {"name": "1.7.10", "protocol": 5}, "players": {"online": 12, "max": 100},
         "description": {"text": "GTNH ", "extra": [{"text": "server"}]}}
    )  # fmt: skip
    status = server_status.ping("127.0.0.1", srv.getsockname()[1])
    srv.close()
    assert (status.online, status.maximum, status.version, status.motd) == (12, 100, "1.7.10", "GTNH server")
    assert b"127.0.0.1" in seen["request"] and seen["request"].endswith(b"\x01\x00")


def test_ping_returns_none_when_unreachable():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.close()
    assert server_status.ping("127.0.0.1", port, timeout=0.5) is None


def _jar(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in entries.items():
            zf.writestr(name, text)


def test_mod_list_reads_mcmod_info_and_falls_back_to_file_names(tmp_path):
    mods = tmp_path / "mods"
    _jar(mods / "gregtech-5.09.51.jar", {"mcmod.info": json.dumps([{"modid": "gregtech", "name": "GregTech", "version": "5.09.51"}])})
    _jar(mods / "1.7.10" / "NEI-2.1.jar", {"mcmod.info": json.dumps({"modListVersion": 2, "modList": [
        {"modid": "NotEnoughItems", "name": "Not Enough Items", "version": "2.1"}, {"modid": "x", "name": "Extra"}]})})  # fmt: skip
    _jar(mods / "sloppy-1.0.jar", {"mcmod.info": '[{"modid": "sloppy", "name": "Sloppy Mod", "version": "1.0",}]'})
    _jar(mods / "plainlib-3.4.5.jar", {"readme.txt": "x"})
    _jar(mods / "off-1.0.jar.disabled", {})
    (mods / "notes.txt").write_text("ignore me")
    (mods / "broken-1.0.jar").write_bytes(b"not a zip")

    found = {m.file: m for m in scan_mods(mods)}
    assert set(found) == {"gregtech-5.09.51.jar", "1.7.10/NEI-2.1.jar", "sloppy-1.0.jar", "plainlib-3.4.5.jar", "off-1.0.jar.disabled", "broken-1.0.jar"}
    assert (found["gregtech-5.09.51.jar"].name, found["gregtech-5.09.51.jar"].version) == ("GregTech", "5.09.51")
    nei = found["1.7.10/NEI-2.1.jar"]
    assert (nei.name, nei.extra_mods) == ("Not Enough Items", 1)
    assert found["sloppy-1.0.jar"].name == "Sloppy Mod"
    assert (found["plainlib-3.4.5.jar"].name, found["plainlib-3.4.5.jar"].version) == ("plainlib", "3.4.5")
    assert found["off-1.0.jar.disabled"].enabled is False and found["broken-1.0.jar"].name == "broken"
    assert scan_mods(tmp_path / "missing") == []


def test_update_check_compares_versions():
    assert updatecheck.is_newer("v1.2.0", "1.1.9")
    assert not updatecheck.is_newer("v1.2.0", "1.2.0")
    assert not updatecheck.is_newer("v9.0.0", "0.0.0-dev")  # development builds never nag
    assert updatecheck.latest_release("") is None
