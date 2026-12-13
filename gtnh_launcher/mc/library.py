"""Library entries of MultiMC/Mojang version files: rules, natives, storage paths and download URLs."""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

from .gradle import Gradle

LIBRARY_BASE = "https://libraries.minecraft.net/"


@dataclass(frozen=True)
class RuntimeContext:
    """The system the game will run on. Names follow MultiMC/Prism: windows|linux|osx|freebsd + x86_64|x86|arm64|arm32."""

    system: str = "linux"
    arch: str = "x86_64"

    @classmethod
    def host(cls) -> "RuntimeContext":
        if sys.platform.startswith("win"):
            system = "windows"
        elif sys.platform == "darwin":
            system = "osx"
        elif "freebsd" in sys.platform:
            system = "freebsd"
        else:
            system = "linux"
        machine = platform.machine().lower()
        if machine in ("amd64", "x86_64", "x64"):
            arch = "x86_64"
        elif machine in ("i386", "i686", "x86"):
            arch = "x86"
        elif machine in ("arm64", "aarch64"):
            arch = "arm64"
        elif machine.startswith("arm"):
            arch = "arm32"
        else:
            arch = machine or "x86_64"
        return cls(system, arch)

    @property
    def classifier(self) -> str:
        return f"{self.system}-{self.arch}"

    @property
    def legacy_arch(self) -> bool:
        """Mojang's original rules only knew x86 and x86_64, so plain "[os]" keys apply to them."""
        return self.arch in ("x86_64", "x86")

    @property
    def bits(self) -> int:
        return 32 if self.arch in ("x86", "arm32") else 64

    def classifier_matches(self, target: str) -> bool:
        return target == self.classifier or (self.legacy_arch and target == self.system)


@dataclass
class Artifact:
    url: str = ""
    sha1: Optional[str] = None
    size: Optional[int] = None
    path: str = ""


def _artifact(obj: Any) -> Optional[Artifact]:
    if not isinstance(obj, dict):
        return None
    size = obj.get("size")
    return Artifact(
        url=str(obj.get("url") or ""),
        sha1=obj.get("sha1") or None,
        size=int(size) if isinstance(size, (int, float)) and size > 0 else None,
        path=str(obj.get("path") or ""),
    )


def rule_action(rule: dict, ctx: RuntimeContext) -> Optional[bool]:
    """True = allow, False = disallow, None = the rule does not apply (defer to earlier rules)."""
    action = rule.get("action")
    if action not in ("allow", "disallow"):
        return None
    os_rule = rule.get("os")
    if isinstance(os_rule, dict):
        name = os_rule.get("name")
        if name is not None and not ctx.classifier_matches(str(name)):
            return None
        arch = os_rule.get("arch")
        if arch is not None and arch != ("x86" if ctx.arch == "x86" else ctx.arch):
            return None
    if rule.get("features"):
        return None  # feature flags (demo mode, custom resolution...) only matter for `arguments`, which we don't use
    return action == "allow"


def rules_allow(rules: list, ctx: RuntimeContext) -> bool:
    if not rules:
        return True
    allowed = False
    for rule in rules:
        result = rule_action(rule, ctx) if isinstance(rule, dict) else None
        if result is not None:
            allowed = result
    return allowed


@dataclass
class Library:
    name: Gradle
    artifact: Optional[Artifact] = None
    classifiers: dict[str, Artifact] = field(default_factory=dict)
    natives: dict[str, str] = field(default_factory=dict)
    extract_exclude: list[str] = field(default_factory=list)
    rules: list = field(default_factory=list)
    hint: str = ""
    base_url: str = ""
    absolute_url: str = ""
    filename: str = ""
    has_downloads: bool = False

    @classmethod
    def from_json(cls, data: dict) -> "Library":
        downloads = data.get("downloads")
        artifact = None
        classifiers: dict[str, Artifact] = {}
        if isinstance(downloads, dict):
            artifact = _artifact(downloads.get("artifact"))
            for key, value in (downloads.get("classifiers") or {}).items():
                art = _artifact(value)
                if art:
                    classifiers[key] = art
        extract = data.get("extract")
        return cls(
            name=Gradle.parse(str(data["name"])),
            artifact=artifact,
            classifiers=classifiers,
            natives={str(k): str(v) for k, v in (data.get("natives") or {}).items()},
            extract_exclude=list(extract.get("exclude") or []) if isinstance(extract, dict) else [],
            rules=list(data.get("rules") or []),
            hint=str(data.get("MMC-hint") or ""),
            base_url=str(data.get("url") or ""),
            absolute_url=str(data.get("MMC-absoluteUrl") or data.get("MMC-absolute_url") or ""),
            filename=str(data.get("MMC-filename") or ""),
            has_downloads=isinstance(downloads, dict),
        )

    # --- classification -------------------------------------------------
    def is_native(self) -> bool:
        return bool(self.natives)

    def is_local(self) -> bool:
        """Shipped inside the instance's libraries/ folder instead of being downloaded."""
        return self.hint == "local"

    def native_classifier(self, ctx: RuntimeContext) -> Optional[str]:
        if ctx.classifier in self.natives:
            return self.natives[ctx.classifier]
        if ctx.legacy_arch and ctx.system in self.natives:
            return self.natives[ctx.system]
        return None

    def active(self, ctx: RuntimeContext) -> bool:
        ok = rules_allow(self.rules, ctx)
        if self.is_native():
            ok = ok and self.native_classifier(ctx) is not None
        return ok

    # --- storage / download ----------------------------------------------
    def rel_path(self, ctx: RuntimeContext) -> str:
        """Path below the shared libraries folder (or just the file name for local libraries)."""
        spec = self.name
        declared = ""
        if self.is_native():
            spec = spec.with_classifier(self.native_classifier(ctx) or "INVALID")
            art = self.classifiers.get((self.native_classifier(ctx) or "").replace("${arch}", str(ctx.bits)))
            declared = art.path if art else ""
        elif self.artifact:
            declared = self.artifact.path
        if declared:
            return declared
        filename = self.filename or spec.filename
        path = f"{spec.group.replace('.', '/')}/{spec.artifact}/{spec.version}/{filename}"
        return path.replace("${arch}", str(ctx.bits))

    def download(self, ctx: RuntimeContext) -> Optional[Artifact]:
        """Where to fetch this library from (None: nothing to download for this system)."""
        if self.is_local():
            return None
        rel = self.rel_path(ctx)
        if self.has_downloads:
            if self.is_native():
                classifier = (self.native_classifier(ctx) or "").replace("${arch}", str(ctx.bits))
                art = self.classifiers.get(classifier)
            else:
                art = self.artifact
            if art is None or not art.url:
                return None
            return Artifact(art.url, art.sha1, art.size, rel)
        if self.absolute_url:
            url = self.absolute_url
        else:
            url = (self.base_url or LIBRARY_BASE).rstrip("/") + "/" + rel
        return Artifact(url, None, None, rel)
