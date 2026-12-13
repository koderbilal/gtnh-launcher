"""Microsoft sign-in for Minecraft: device-code OAuth -> Xbox Live -> XSTS -> Minecraft services.

The device-code flow needs no browser embedded in the launcher and no client secret: the user opens a
short URL on any device and types a code. It requires an Azure application (client) ID that Mojang has
approved for the Minecraft API; see "Microsoft sign-in" in the README.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from ..i18n import bi
from ..util import LauncherError, http_json

ENDPOINTS = {
    "device": "https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode",
    "token": "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
    "xbl": "https://user.auth.xboxlive.com/user/authenticate",
    "xsts": "https://xsts.auth.xboxlive.com/xsts/authorize",
    "mc_login": "https://api.minecraftservices.com/launcher/login",
    "profile": "https://api.minecraftservices.com/minecraft/profile",
}
SCOPE = "XboxLive.signin offline_access"
XBL_HEADERS = {"x-xbl-contract-version": "1", "Accept": "application/json"}


class AuthError(LauncherError):
    """Sign-in failed; the message is meant for the user."""


@dataclass
class DeviceCode:
    user_code: str
    device_code: str
    verification_uri: str
    expires_in: int
    interval: int


@dataclass
class MsaTokens:
    access_token: str
    refresh_token: str
    expires_at: float


@dataclass
class McLogin:
    access_token: str
    expires_at: float
    uuid: str
    name: str
    skin_url: str = ""


XSTS_ERRORS = {
    2148916233: (
        "Bu Microsoft hesabında Xbox profili yok. Önce minecraft.net'ten oyunu satın alın veya hesabı oluşturun.",
        "This Microsoft account has no Xbox profile. Buy the game on minecraft.net or create the profile first.",
    ),
    2148916235: (
        "Xbox Live ülkenizde kullanılamıyor.",
        "Xbox Live is not available in your country.",
    ),
    2148916236: (
        "Bu hesap yaş doğrulaması gerektiriyor. login.live.com üzerinden yaşınızı doğrulayın.",
        "This account requires proof of age. Sign in at login.live.com to provide it.",
    ),
    2148916237: (
        "Bu hesap yaş doğrulaması gerektiriyor. login.live.com üzerinden yaşınızı doğrulayın.",
        "This account requires proof of age. Sign in at login.live.com to provide it.",
    ),
    2148916238: (
        "Bu hesap 18 yaşından küçük ve bir aile grubuna bağlı değil. account.microsoft.com/family üzerinden ekleyin.",
        "This account is under 18 and not part of a family group. Add it at account.microsoft.com/family.",
    ),
    2148916227: (
        "Bu hesap Xbox tarafından yasaklanmış.",
        "This account was banned by Xbox.",
    ),
    2148916229: (
        "Bu hesap kısıtlı; ebeveyniniz çevrimiçi oynamanıza izin vermemiş.",
        "This account is restricted; your guardian has not allowed online play.",
    ),
    2148916234: (
        "Bu hesap Xbox Hizmet Şartları'nı kabul etmemiş. Giriş yapıp kabul edin.",
        "This account has not accepted the Xbox Terms of Service. Sign in and accept them.",
    ),
}


def _need_client_id(client_id: str) -> None:
    if not client_id:
        raise AuthError(
            bi(
                "Microsoft girişi için Azure uygulama kimliği (client ID) gerekli. README'ye bakın.",
                "Microsoft sign-in needs an Azure application (client) ID. See the README.",
            )
        )


def start_device_flow(client_id: str) -> DeviceCode:
    _need_client_id(client_id)
    status, body = http_json(ENDPOINTS["device"], data={"client_id": client_id, "scope": SCOPE})
    if status != 200 or not isinstance(body, dict) or not body.get("device_code"):
        detail = (body or {}).get("error_description") if isinstance(body, dict) else None
        raise AuthError(
            bi(
                f"Microsoft giriş kodu alınamadı (HTTP {status}). {detail or ''}".strip(),
                f"Could not get a Microsoft sign-in code (HTTP {status}). {detail or ''}".strip(),
            )
        )
    return DeviceCode(
        user_code=str(body["user_code"]),
        device_code=str(body["device_code"]),
        verification_uri=str(body.get("verification_uri") or "https://www.microsoft.com/link"),
        expires_in=int(body.get("expires_in") or 900),
        interval=max(1, int(body.get("interval") or 5)),
    )


def _tokens_from(body: dict) -> MsaTokens:
    return MsaTokens(
        access_token=str(body["access_token"]),
        refresh_token=str(body.get("refresh_token") or ""),
        expires_at=time.time() + int(body.get("expires_in") or 3600),
    )


def poll_device_flow(
    client_id: str,
    code: DeviceCode,
    cancel: Optional[threading.Event] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> MsaTokens:
    """Wait until the user finished signing in (blocks; run it in a worker thread)."""
    deadline = time.time() + code.expires_in
    interval = code.interval
    while time.time() < deadline:
        if cancel is not None and cancel.is_set():
            raise AuthError(bi("Giriş iptal edildi.", "Sign-in cancelled."))
        sleep(interval)
        status, body = http_json(
            ENDPOINTS["token"],
            data={
                "client_id": client_id,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": code.device_code,
            },
        )
        if status == 200 and isinstance(body, dict) and body.get("access_token"):
            return _tokens_from(body)
        error = (body or {}).get("error") if isinstance(body, dict) else None
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        if error in ("authorization_declined", "access_denied"):
            raise AuthError(bi("Giriş reddedildi.", "Sign-in was declined."))
        if error == "expired_token":
            break
        detail = (body or {}).get("error_description") if isinstance(body, dict) else ""
        raise AuthError(bi(f"Microsoft girişi başarısız: {error or status} {detail}", f"Microsoft sign-in failed: {error or status} {detail}"))
    raise AuthError(bi("Giriş kodunun süresi doldu. Tekrar deneyin.", "The sign-in code expired. Try again."))


def refresh_msa(client_id: str, refresh_token: str) -> MsaTokens:
    _need_client_id(client_id)
    status, body = http_json(
        ENDPOINTS["token"],
        data={"client_id": client_id, "grant_type": "refresh_token", "refresh_token": refresh_token, "scope": SCOPE},
    )
    if status == 200 and isinstance(body, dict) and body.get("access_token"):
        tokens = _tokens_from(body)
        tokens.refresh_token = tokens.refresh_token or refresh_token
        return tokens
    if status in (400, 401):
        raise AuthError(bi("Oturum süresi dolmuş; lütfen yeniden giriş yapın.", "Your session expired; please sign in again."))
    raise AuthError(bi(f"Microsoft oturumu yenilenemedi (HTTP {status}).", f"Could not refresh the Microsoft session (HTTP {status})."))


def _xbox_token(url: str, payload: dict) -> tuple[str, str]:
    status, body = http_json(url, json_body=payload, headers=XBL_HEADERS)
    if status == 401 and isinstance(body, dict) and body.get("XErr") in XSTS_ERRORS:
        tr, en = XSTS_ERRORS[body["XErr"]]
        raise AuthError(bi(tr, en))
    if status != 200 or not isinstance(body, dict):
        raise AuthError(bi(f"Xbox girişi başarısız (HTTP {status}).", f"Xbox sign-in failed (HTTP {status})."))
    try:
        return str(body["Token"]), str(body["DisplayClaims"]["xui"][0]["uhs"])
    except (KeyError, IndexError, TypeError):
        raise AuthError(bi("Xbox yanıtı beklenmedik biçimde.", "Unexpected Xbox response."))


def minecraft_login(msa_access_token: str) -> McLogin:
    """Exchange a Microsoft access token for a Minecraft session and read the profile."""
    xbl_token, uhs = _xbox_token(
        ENDPOINTS["xbl"],
        {
            "Properties": {"AuthMethod": "RPS", "SiteName": "user.auth.xboxlive.com", "RpsTicket": f"d={msa_access_token}"},
            "RelyingParty": "http://auth.xboxlive.com",
            "TokenType": "JWT",
        },
    )
    xsts_token, xsts_uhs = _xbox_token(
        ENDPOINTS["xsts"],
        {
            "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
            "RelyingParty": "rp://api.minecraftservices.com/",
            "TokenType": "JWT",
        },
    )
    status, body = http_json(
        ENDPOINTS["mc_login"], json_body={"xtoken": f"XBL3.0 x={xsts_uhs or uhs};{xsts_token}", "platform": "PC_LAUNCHER"}
    )
    if status == 403:
        raise AuthError(
            bi(
                "Mojang bu uygulama kaydını reddetti (HTTP 403). Azure uygulamasının Minecraft API için onaylanması gerekir; README'ye bakın.",
                "Mojang rejected this app registration (HTTP 403). The Azure application must be approved for the Minecraft API; see the README.",
            )
        )
    if status != 200 or not isinstance(body, dict) or not body.get("access_token"):
        raise AuthError(bi(f"Minecraft girişi başarısız (HTTP {status}).", f"Minecraft sign-in failed (HTTP {status})."))
    mc_token = str(body["access_token"])
    expires_at = time.time() + int(body.get("expires_in") or 86400)

    status, profile = http_json(ENDPOINTS["profile"], headers={"Authorization": f"Bearer {mc_token}"})
    if status == 404:
        raise AuthError(
            bi(
                "Bu hesapta Minecraft: Java Edition yok. Oyunu minecraft.net'ten satın alın.",
                "This account does not own Minecraft: Java Edition. Buy it on minecraft.net.",
            )
        )
    if status != 200 or not isinstance(profile, dict) or not profile.get("id"):
        raise AuthError(bi(f"Minecraft profili alınamadı (HTTP {status}).", f"Could not read the Minecraft profile (HTTP {status})."))
    skin = next((s for s in profile.get("skins") or [] if isinstance(s, dict) and s.get("state") == "ACTIVE"), None)
    skin_url = str((skin or {}).get("url") or "").replace("http://", "https://", 1)
    return McLogin(mc_token, expires_at, str(profile["id"]).replace("-", ""), str(profile["name"]), skin_url)
