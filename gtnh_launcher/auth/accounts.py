"""Stored accounts (Microsoft and offline) and the game session built from them."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

from .. import paths
from ..i18n import bi
from ..mc.launch import Session
from ..util import atomic_write_json, read_json
from . import microsoft
from .microsoft import AuthError, McLogin, MsaTokens

NAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")
REFRESH_MARGIN = 300  # seconds: renew the Minecraft token this long before it expires


def offline_uuid(name: str) -> str:
    """The UUID a vanilla server in offline mode gives this name (so worlds and inventories line up)."""
    digest = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30  # version 3
    digest[8] = (digest[8] & 0x3F) | 0x80  # IETF variant
    return digest.hex()


@dataclass
class Account:
    type: str  # "msa" | "offline"
    name: str
    uuid: str
    skin_url: str = ""
    refresh_token: str = ""  # Microsoft accounts only
    client_id: str = ""  # the Azure app the refresh token belongs to
    mc_token: str = ""
    mc_expires: float = 0.0

    @property
    def id(self) -> str:
        return f"{self.type}:{self.uuid}"

    @property
    def is_microsoft(self) -> bool:
        return self.type == "msa"


class AccountStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = path or (paths.data_dir() / "accounts.json")
        self._lock = threading.RLock()
        self.accounts: list[Account] = []
        known = {f.name for f in fields(Account)}
        data = read_json(self.path, {}) or {}
        for raw in data.get("accounts", []):
            if isinstance(raw, dict) and raw.get("type") in ("msa", "offline") and raw.get("uuid"):
                self.accounts.append(Account(**{k: v for k, v in raw.items() if k in known}))

    def save(self) -> None:
        with self._lock:
            atomic_write_json(self.path, {"accounts": [asdict(a) for a in self.accounts]}, private=True)

    def get(self, account_id: str) -> Optional[Account]:
        return next((a for a in self.accounts if a.id == account_id), None)

    def _upsert(self, account: Account) -> Account:
        with self._lock:
            for i, existing in enumerate(self.accounts):
                if existing.id == account.id:
                    self.accounts[i] = account
                    break
            else:
                self.accounts.append(account)
            self.save()
        return account

    def add_offline(self, name: str) -> Account:
        name = name.strip()
        if not NAME_RE.match(name):
            raise AuthError(
                bi(
                    "Oyuncu adı 3-16 karakter olmalı; yalnızca harf, rakam ve _ kullanılabilir.",
                    "Player names are 3-16 characters: letters, digits and _ only.",
                )
            )
        return self._upsert(Account(type="offline", name=name, uuid=offline_uuid(name)))

    def add_microsoft(self, login: McLogin, tokens: MsaTokens, client_id: str) -> Account:
        return self._upsert(
            Account(
                type="msa",
                name=login.name,
                uuid=login.uuid,
                skin_url=login.skin_url,
                refresh_token=tokens.refresh_token,
                client_id=client_id,
                mc_token=login.access_token,
                mc_expires=login.expires_at,
            )
        )

    def remove(self, account_id: str) -> None:
        with self._lock:
            self.accounts = [a for a in self.accounts if a.id != account_id]
            self.save()

    def session_for(self, account: Account, client_id: str = "") -> Session:
        """A session the game can start with; renews expired Microsoft tokens first."""
        if not account.is_microsoft:
            return Session(account.name, account.uuid, "0", "legacy")
        if account.mc_token and account.mc_expires - time.time() > REFRESH_MARGIN:
            return Session(account.name, account.uuid, account.mc_token, "msa")
        client_id = client_id or account.client_id
        if not account.refresh_token or (account.client_id and account.client_id != client_id):
            raise AuthError(bi("Oturum geçersiz; lütfen yeniden giriş yapın.", "Your session is no longer valid; please sign in again."))
        tokens = microsoft.refresh_msa(client_id, account.refresh_token)
        login = microsoft.minecraft_login(tokens.access_token)
        refreshed = Account(
            type="msa",
            name=login.name,
            uuid=login.uuid,
            skin_url=login.skin_url,
            refresh_token=tokens.refresh_token,
            client_id=client_id,
            mc_token=login.access_token,
            mc_expires=login.expires_at,
        )
        with self._lock:  # replace in place even if the profile data changed
            self.accounts = [refreshed if a.id == account.id else a for a in self.accounts]
            self.save()
        return Session(refreshed.name, refreshed.uuid, refreshed.mc_token, "msa")
