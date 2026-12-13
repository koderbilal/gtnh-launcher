"""Combine the components of an instance (mmc-pack.json + patches/*.json) into one launch profile.

Components are applied in the order listed in mmc-pack.json, exactly like Prism/MultiMC do: the last non-empty
main class / arguments win, tweakers, traits and JVM arguments accumulate, and a library replaces an earlier
one of the same name only when its version is newer.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

from .. import paths
from ..i18n import bi
from ..util import LauncherError, atomic_write_json, fetch_json, read_json, safe_join
from .library import Library, RuntimeContext
from .version import compare_versions

META_URL = "https://meta.prismlauncher.org/v1"
MINECRAFT_UID = "net.minecraft"


@dataclass
class AssetIndexInfo:
    id: str
    url: str
    sha1: Optional[str] = None
    size: Optional[int] = None


@dataclass
class Component:
    uid: str
    version: str
    data: dict
    source: str  # "patch" (shipped in the instance) or "meta" (fetched from the meta server)


@dataclass
class LaunchProfile:
    components: list[Component] = field(default_factory=list)
    minecraft_version: str = ""
    version_type: str = ""
    main_class: str = ""
    minecraft_arguments: str = ""
    jvm_args: list[str] = field(default_factory=list)
    tweakers: list[str] = field(default_factory=list)
    traits: set[str] = field(default_factory=set)
    libraries: list[Library] = field(default_factory=list)
    native_libraries: list[Library] = field(default_factory=list)
    maven_files: list[Library] = field(default_factory=list)
    main_jar: Optional[Library] = None
    asset_index: Optional[AssetIndexInfo] = None
    compatible_java_majors: list[int] = field(default_factory=list)

    def has_component(self, uid: str) -> bool:
        return any(c.uid == uid for c in self.components)

    # --- applying components ---------------------------------------------
    def _apply_library(self, lib: Library, ctx: RuntimeContext) -> None:
        if not lib.active(ctx):
            return
        target = self.native_libraries if lib.is_native() else self.libraries
        matches = [i for i, existing in enumerate(target) if existing.name.matches_name(lib.name)]
        if not matches:
            target.append(lib)
        elif len(matches) == 1 and compare_versions(lib.name.version, target[matches[0]].name.version) > 0:
            target[matches[0]] = lib

    def apply(self, comp: Component, ctx: RuntimeContext) -> None:
        data = comp.data
        self.components.append(comp)
        if comp.uid == MINECRAFT_UID:
            self.minecraft_version = comp.version
            self.version_type = str(data.get("type") or self.version_type)
            index = data.get("assetIndex")
            if isinstance(index, dict) and index.get("id"):
                self.asset_index = AssetIndexInfo(
                    id=str(index["id"]),
                    url=str(index.get("url") or ""),
                    sha1=index.get("sha1"),
                    size=index.get("size"),
                )
            elif data.get("assets"):  # very old version files only name the index
                asset_id = str(data["assets"])
                self.asset_index = AssetIndexInfo(
                    id=asset_id, url=f"https://s3.amazonaws.com/Minecraft.Download/indexes/{asset_id}.json"
                )
        if isinstance(data.get("mainJar"), dict):
            self.main_jar = Library.from_json(data["mainJar"])
        if data.get("mainClass"):
            self.main_class = str(data["mainClass"])
        if data.get("minecraftArguments"):
            self.minecraft_arguments = str(data["minecraftArguments"])

        new_tweakers = [str(t) for t in data.get("+tweakers") or []]
        if new_tweakers:  # a tweaker that is applied again moves to the end of the sequence
            self.tweakers = [t for t in self.tweakers if t not in new_tweakers] + new_tweakers
        self.traits.update(str(t) for t in data.get("+traits") or [])
        self.jvm_args.extend(str(a) for a in data.get("+jvmArgs") or [])
        self.compatible_java_majors.extend(int(m) for m in data.get("compatibleJavaMajors") or [])

        for raw in data.get("libraries") or []:
            self._apply_library(Library.from_json(raw), ctx)
        for raw in data.get("mavenFiles") or []:
            lib = Library.from_json(raw)
            if lib.active(ctx) and not lib.is_native():
                self.maven_files.append(lib)

    # --- resolved files ----------------------------------------------------
    def library_path(self, lib: Library, instance_dir: Path, ctx: RuntimeContext) -> Path:
        rel = lib.rel_path(ctx)
        if lib.is_local():
            return instance_dir / "libraries" / Path(rel).name
        return safe_join(paths.libraries_dir(), rel)  # `rel` comes from downloaded metadata: never trust it blindly

    def classpath(self, instance_dir: Path, ctx: RuntimeContext) -> list[Path]:
        """Libraries first, the Minecraft jar last (as MultiMC orders it). Maven files are downloaded but, like in
        Prism, not put on the classpath."""
        files = [self.library_path(lib, instance_dir, ctx) for lib in self.libraries]
        if self.main_jar:
            files.append(self.library_path(self.main_jar, instance_dir, ctx))
        seen: set[str] = set()
        unique = []
        for f in files:
            key = os.path.normcase(str(f))
            if key not in seen:
                seen.add(key)
                unique.append(f)
        return unique

    def native_jars(self, instance_dir: Path, ctx: RuntimeContext) -> list[tuple[Library, Path]]:
        return [(lib, self.library_path(lib, instance_dir, ctx)) for lib in self.native_libraries]

    def all_libraries(self) -> list[Library]:
        libs = list(self.libraries) + list(self.native_libraries) + list(self.maven_files)
        if self.main_jar:
            libs.append(self.main_jar)
        return libs


def read_pack(instance_dir: Path) -> list[dict]:
    pack = read_json(instance_dir / "mmc-pack.json", None)
    comps = pack.get("components") if isinstance(pack, dict) else None
    if not comps:
        raise LauncherError(
            bi(
                f"Bu klasör bir GTNH örneği değil (mmc-pack.json yok): {instance_dir}",
                f"Not a GTNH instance (mmc-pack.json missing): {instance_dir}",
            )
        )
    return [c for c in comps if isinstance(c, dict) and c.get("uid")]


def fetch_meta(uid: str, version: str, fetch: Callable[[str], object] = fetch_json) -> dict:
    """Component file from the Prism meta server, cached on disk."""
    base = os.environ.get("GTNH_META_URL") or META_URL
    # uid and version come from the pack's mmc-pack.json: they must stay plain names, never paths
    cached = safe_join(paths.meta_dir(), f"{uid}/{version}.json")
    data = read_json(cached, None)
    if isinstance(data, dict):
        return data
    try:
        data = fetch(f"{base}/{quote(uid, safe='')}/{quote(version, safe='')}.json")
    except LauncherError as e:
        raise LauncherError(
            bi(
                f"{uid} {version} bileşen bilgisi alınamadı: {e}",
                f"Could not get component data for {uid} {version}: {e}",
            )
        )
    if not isinstance(data, dict):
        raise LauncherError(bi(f"{uid} {version}: beklenmeyen yanıt", f"{uid} {version}: unexpected response"))
    atomic_write_json(cached, data)
    return data


def load_profile(
    instance_dir: Path,
    ctx: Optional[RuntimeContext] = None,
    fetch: Callable[[str], object] = fetch_json,
) -> LaunchProfile:
    ctx = ctx or RuntimeContext.host()
    profile = LaunchProfile()
    for entry in read_pack(instance_dir):
        uid, version = str(entry["uid"]), str(entry.get("version") or "")
        patch = instance_dir / "patches" / f"{uid}.json"
        data = read_json(patch, None) if patch.is_file() else None
        source = "patch"
        if not isinstance(data, dict):
            if not version:
                raise LauncherError(bi(f"{uid}: sürüm belirtilmemiş", f"{uid}: no version given"))
            data, source = fetch_meta(uid, version, fetch), "meta"
        try:
            profile.apply(Component(uid, version, data, source), ctx)
        except (KeyError, ValueError, TypeError) as e:
            raise LauncherError(bi(f"{uid} bileşeni bozuk: {e}", f"Component {uid} is malformed: {e}"))
    if not profile.main_class:
        raise LauncherError(bi("Ana sınıf (mainClass) bulunamadı", "No main class found in the instance's components"))
    if not profile.minecraft_version:
        raise LauncherError(bi("Minecraft bileşeni bulunamadı", "The instance has no Minecraft component"))
    if profile.asset_index is None:
        raise LauncherError(bi("Varlık dizini bilgisi bulunamadı", "No asset index information found"))
    return profile
