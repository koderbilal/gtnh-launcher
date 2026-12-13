import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest

from gtnh_launcher.auth import microsoft
from gtnh_launcher.auth.accounts import AccountStore, offline_uuid
from gtnh_launcher.auth.microsoft import AuthError


PROFILE_UUID = "0a1b2c3d4e5f60718293a4b5c6d7e8f9"


class Services:
    """Pretends to be Microsoft, Xbox Live and the Minecraft services."""

    def __init__(self):
        self.pending_polls = 2
        self.calls: list[tuple[str, str]] = []
        self.profile_status = 200
        self.login_status = 200
        self.xsts_error = None
        self.revoked_refresh = False

    def handler(self):
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                if "json" in (self.headers.get("Content-Type") or ""):
                    return json.loads(raw)
                return {k: v[0] for k, v in parse_qs(raw).items()}

            def do_POST(self):
                body = self._body()
                outer.calls.append((self.path, json.dumps(body)))
                if self.path == "/device":
                    return self._send(200, {"user_code": "ABCD1234", "device_code": "dev-1", "verification_uri": "https://www.microsoft.com/link", "expires_in": 900, "interval": 1})
                if self.path == "/token":
                    if body["grant_type"].endswith("device_code"):
                        if outer.pending_polls > 0:
                            outer.pending_polls -= 1
                            return self._send(400, {"error": "authorization_pending"})
                        return self._send(200, {"access_token": "msa-access", "refresh_token": "msa-refresh", "expires_in": 3600})
                    if outer.revoked_refresh:
                        return self._send(400, {"error": "invalid_grant"})
                    return self._send(200, {"access_token": "msa-access-2", "refresh_token": "msa-refresh-2", "expires_in": 3600})
                if self.path == "/xbl":
                    assert body["Properties"]["RpsTicket"].startswith("d=msa-access")
                    return self._send(200, {"Token": "xbl-token", "DisplayClaims": {"xui": [{"uhs": "uhs123"}]}})
                if self.path == "/xsts":
                    if outer.xsts_error:
                        return self._send(401, {"XErr": outer.xsts_error})
                    assert body["RelyingParty"] == "rp://api.minecraftservices.com/"
                    return self._send(200, {"Token": "xsts-token", "DisplayClaims": {"xui": [{"uhs": "uhs123"}]}})
                if self.path == "/mc_login":
                    if outer.login_status != 200:
                        return self._send(outer.login_status, {"error": "x"})
                    assert body["xtoken"] == "XBL3.0 x=uhs123;xsts-token"
                    return self._send(200, {"access_token": "mc-token", "expires_in": 86400})
                self._send(404, {})

            def do_GET(self):
                if self.path == "/profile":
                    assert self.headers["Authorization"] == "Bearer mc-token"
                    if outer.profile_status != 200:
                        return self._send(outer.profile_status, {})
                    return self._send(200, {"id": "0a1b2c3d-4e5f-6071-8293-a4b5c6d7e8f9", "name": "Steve", "skins": [{"state": "INACTIVE", "url": "http://t/old"}, {"state": "ACTIVE", "url": "http://textures.minecraft.net/texture/abc"}]})
                self._send(404, {})

        return H


@pytest.fixture
def services(monkeypatch):
    svc = Services()
    server = ThreadingHTTPServer(("127.0.0.1", 0), svc.handler())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    for key in microsoft.ENDPOINTS:
        monkeypatch.setitem(microsoft.ENDPOINTS, key, f"{base}/{key}")
    yield svc
    server.shutdown()
    server.server_close()


def test_device_flow_end_to_end(services):
    code = microsoft.start_device_flow("client-1")
    assert (code.user_code, code.interval) == ("ABCD1234", 1)
    waits = []
    tokens = microsoft.poll_device_flow("client-1", code, sleep=waits.append)
    assert (tokens.access_token, tokens.refresh_token) == ("msa-access", "msa-refresh")
    assert len(waits) == 3  # two "pending" answers, then success
    login = microsoft.minecraft_login(tokens.access_token)
    assert (login.name, login.uuid, login.access_token) == ("Steve", "0a1b2c3d4e5f60718293a4b5c6d7e8f9", "mc-token")
    assert login.skin_url == "https://textures.minecraft.net/texture/abc"  # the active skin, over https


def test_a_client_id_is_required():
    with pytest.raises(AuthError, match="client"):
        microsoft.start_device_flow("")


def test_xsts_errors_are_explained(services):
    services.xsts_error = 2148916233
    with pytest.raises(AuthError, match="Xbox profile"):
        microsoft.minecraft_login("msa-access")
    services.xsts_error = 2148916238
    with pytest.raises(AuthError, match="family"):
        microsoft.minecraft_login("msa-access")


def test_account_without_the_game_and_unapproved_app(services):
    services.profile_status = 404
    with pytest.raises(AuthError, match="does not own"):
        microsoft.minecraft_login("msa-access")
    services.profile_status, services.login_status = 200, 403
    with pytest.raises(AuthError, match="app registration"):
        microsoft.minecraft_login("msa-access")


def test_offline_uuid_matches_vanilla():
    assert offline_uuid("Notch") == "b50ad385829d3141a2167e7d7539ba7f"
    assert len(offline_uuid("x_y")) == 32


def test_offline_accounts_and_name_validation(tmp_path):
    store = AccountStore(tmp_path / "accounts.json")
    acc = store.add_offline("  Ayhan_K ")
    assert (acc.type, acc.name, acc.id) == ("offline", "Ayhan_K", f"offline:{offline_uuid('Ayhan_K')}")
    for bad in ("ab", "x" * 17, "has space", "türkçe", ""):
        with pytest.raises(AuthError):
            store.add_offline(bad)
    session = store.session_for(acc)
    assert (session.name, session.access_token, session.user_type) == ("Ayhan_K", "0", "legacy")
    assert AccountStore(tmp_path / "accounts.json").get(acc.id) == acc  # persisted
    store.remove(acc.id)
    assert not AccountStore(tmp_path / "accounts.json").accounts


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_account_file_is_private(tmp_path):
    store = AccountStore(tmp_path / "accounts.json")
    store.add_offline("Steve")
    assert (tmp_path / "accounts.json").stat().st_mode & 0o777 == 0o600


def test_microsoft_session_is_refreshed_when_expired(services, tmp_path):
    store = AccountStore(tmp_path / "accounts.json")
    tokens = microsoft.MsaTokens("msa-access", "msa-refresh", time.time() + 3600)
    acc = store.add_microsoft(microsoft.McLogin("mc-old", time.time() - 10, PROFILE_UUID, "Steve"), tokens, "client-1")
    session = store.session_for(acc, "client-1")
    assert (session.access_token, session.user_type) == ("mc-token", "msa")
    stored = AccountStore(tmp_path / "accounts.json").accounts[0]
    assert stored.refresh_token == "msa-refresh-2" and stored.mc_token == "mc-token"
    # still valid now: no further network round trip
    count = len(services.calls)
    assert store.session_for(stored, "client-1").access_token == "mc-token"
    assert len(services.calls) == count


def test_revoked_refresh_token_asks_to_sign_in_again(services, tmp_path):
    services.revoked_refresh = True
    store = AccountStore(tmp_path / "accounts.json")
    acc = store.add_microsoft(microsoft.McLogin("mc-old", time.time() - 10, "u" * 32, "Steve"),
                              microsoft.MsaTokens("a", "msa-refresh", 0), "client-1")  # fmt: skip
    with pytest.raises(AuthError, match="sign in again"):
        store.session_for(acc, "client-1")
    with pytest.raises(AuthError, match="sign in again"):
        store.session_for(acc, "another-client")  # tokens belong to a different Azure app
