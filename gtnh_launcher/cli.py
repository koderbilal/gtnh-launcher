"""Command line interface: scripting, headless use and diagnostics (with no arguments the GUI starts instead)."""

from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path
from typing import Optional, Sequence

from . import __version__, config, i18n, instances, javas, launcher, paths
from .auth import microsoft
from .auth.accounts import Account, AccountStore, offline_uuid
from .cfg import find_version_in_text
from .config import Settings
from .external import read_external
from .i18n import bi
from .instances import Instance
from .mc.launch import Session
from .update import OPTIONAL_ITEMS, MigrationOptions, detect_user_mods, update_instance
from .util import Cancelled, LauncherError, Reporter
from .versions import GtnhVersion, fetch_daily_versions, fetch_versions, upgrade_skips_major


class Progress:
    """Prints a line for every 10 % so logs stay readable."""

    def __init__(self) -> None:
        self._last: dict[str, int] = {}

    def __call__(self, label: str, fraction: Optional[float]) -> None:
        if fraction is None:
            return
        step = int(fraction * 100) // 10 * 10
        if self._last.get(label) != step:
            self._last[label] = step
            print(f"  {label}: {step}%", flush=True)


def make_reporter() -> Reporter:
    return Reporter(log=lambda m: print(m, flush=True), progress=Progress())


# ------------------------------------------------------------------------------------------- lookups
def find_version(spec: str) -> GtnhVersion:
    low = spec.lower()
    if low == "daily":
        dailies = fetch_daily_versions()
        if not dailies:
            raise LauncherError(bi("Günlük sürüm bulunamadı.", "No daily build found."))
        return dailies[0]
    versions = fetch_versions()
    if low in ("latest", "stable"):
        found = next((v for v in versions if v.is_stable), None)
    else:
        pool = versions + (fetch_daily_versions() if low.startswith("daily") else [])
        found = next((v for v in pool if v.id.lower() == low), None)
    if found is None:
        raise LauncherError(bi(f"Sürüm bulunamadı: {spec}", f"Version not found: {spec}"))
    return found


def find_instance(ref: Optional[str]) -> Instance:
    found = instances.list_instances()
    if not found:
        raise LauncherError(bi("Kurulu sürüm yok. Önce 'install' çalıştırın.", "No version is installed. Run 'install' first."))
    if ref:
        low = ref.lower()
        for inst in found:
            if low in (inst.id.lower(), inst.name.lower()):
                return inst
        raise LauncherError(bi(f"Kurulum bulunamadı: {ref}", f"Installation not found: {ref}"))
    return instances.get_instance(str(Settings().get("current_instance") or "")) or found[0]


def find_account(store: AccountStore, settings: Settings, ref: Optional[str]) -> Optional[Account]:
    if ref:
        low = ref.lower()
        for acc in store.accounts:
            if low in (acc.id.lower(), acc.name.lower()):
                return acc
        raise LauncherError(bi(f"Hesap bulunamadı: {ref}", f"Account not found: {ref}"))
    return store.get(str(settings.get("current_account") or "")) or (store.accounts[0] if store.accounts else None)


def source_version(path: Path) -> Optional[str]:
    inst = instances.read_instance(path)
    if inst:
        return inst.version
    ext = read_external(path, "")
    return ext.version if ext else find_version_in_text(path.name)


def parse_server(value: Optional[str]) -> tuple[str, int]:
    if not value:
        return "", 25565
    host, _, port = value.partition(":")
    return host, int(port) if port.isdigit() else 25565


# ------------------------------------------------------------------------------------------ commands
def cmd_list(args: argparse.Namespace) -> int:
    rows = fetch_daily_versions() if args.daily else [v for v in fetch_versions() if args.all or v.is_stable]
    for v in rows:
        print(f"{v.id:<30} {v.release_date:<11} {v.channel:<7} java<={v.max_java}")
    return 0


def cmd_instances(_args: argparse.Namespace) -> int:
    current = Settings().get("current_instance")
    found = instances.list_instances()
    for inst in found:
        print(f"{'*' if inst.id == current else ' '} {inst.id}  [{inst.version or '?'}] {inst.variant}  {inst.path}")
    if not found:
        print(bi("Kurulu sürüm yok.", "No versions installed."))
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    version = find_version(args.version)
    variant = "java8" if args.java8 else "modern"
    name = args.name or instances.default_instance_name(version, variant)
    inst = instances.install_instance(version, variant, name, make_reporter())
    Settings().set("current_instance", inst.id)
    print(inst.path)
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    version = find_version(args.version)
    variant = "java8" if args.java8 else "modern"
    source = Path(args.source).expanduser()
    if not source.is_dir():
        source = find_instance(args.source).path
    old = source_version(source)
    if upgrade_skips_major(old, version.id) and not args.force:
        print(
            bi(
                f"Uyarı: {old} → {version.id} birden fazla ana sürümü atlıyor. Önce ara sürüme yükseltin veya --force kullanın.",
                f"Warning: {old} → {version.id} skips a major version. Update to the intermediate version first, or use --force.",
            ),
            file=sys.stderr,
        )
        return 1
    valid = {i.id for i in OPTIONAL_ITEMS}
    chosen = valid if args.optional == "all" else {x for x in (args.optional or "").split(",") if x}
    unknown = chosen - valid
    if unknown:
        raise LauncherError(bi(f"Bilinmeyen --optional değerleri: {sorted(unknown)}", f"Unknown --optional values: {sorted(unknown)}"))
    extra: list[str] = []
    if args.extra_mods:
        current = instances.read_instance(source)
        old_variant = current.variant if current else instances.detect_variant(source)
        mods, known = detect_user_mods(source, fetch_versions(), old, version, variant, old_variant)
        if known:
            extra = mods
        else:
            print(bi("Uyarı: eski paketin mod listesi alınamadı; ek modlar atlandı.", "Warning: could not read the stock mod list; extra mods skipped."), file=sys.stderr)
    opts = MigrationOptions(optional=chosen, extra_mods=extra, copy_memory=not args.no_memory, copy_jvm_args=args.jvm_args)
    name = args.name or instances.default_instance_name(version, variant)
    inst = update_instance(source, version, variant, name, opts, make_reporter())
    Settings().set("current_instance", inst.id)
    print(inst.path)
    return 0


def device_login(store: AccountStore, settings: Settings) -> Account:
    client_id = config.ms_client_id(settings)
    code = microsoft.start_device_flow(client_id)
    print(bi("Tarayıcıda şu adresi açın:", "Open this address in your browser:"), code.verification_uri)
    print(bi("Kod:", "Code:"), code.user_code, flush=True)
    tokens = microsoft.poll_device_flow(client_id, code)
    login = microsoft.minecraft_login(tokens.access_token)
    return store.add_microsoft(login, tokens, client_id)


def cmd_accounts(args: argparse.Namespace) -> int:
    store, settings = AccountStore(), Settings()
    if args.action == "list":
        current = settings.get("current_account")
        for acc in store.accounts:
            print(f"{'*' if acc.id == current else ' '} {acc.name:<18} {acc.type:<8} {acc.id}")
        if not store.accounts:
            print(bi("Hesap yok.", "No accounts."))
        return 0
    if args.action == "add-offline":
        if not args.target:
            raise LauncherError(bi("Bir oyuncu adı verin.", "Give a player name."))
        acc = store.add_offline(args.target)
    elif args.action == "login":
        acc = device_login(store, settings)
    elif args.action == "remove":
        acc = find_account(store, settings, args.target)
        if acc is None:
            raise LauncherError(bi("Hesap yok.", "No accounts."))
        store.remove(acc.id)
        print(bi(f"Kaldırıldı: {acc.name}", f"Removed: {acc.name}"))
        return 0
    else:  # use
        acc = find_account(store, settings, args.target)
        if acc is None:
            raise LauncherError(bi("Hesap yok.", "No accounts."))
    settings.set("current_account", acc.id)
    print(bi(f"Aktif hesap: {acc.name}", f"Active account: {acc.name}"))
    return 0


def cmd_launch(args: argparse.Namespace) -> int:
    settings, store = Settings(), AccountStore()
    inst = find_instance(args.instance)
    account = find_account(store, settings, args.account)
    host, port = parse_server(args.server)
    if args.dry_run:
        session = (
            Session(account.name, account.uuid, "0", "legacy") if account else Session("Player", offline_uuid("Player"), "0", "legacy")
        )
    else:
        if account is None:
            raise LauncherError(bi("Hesap yok. 'accounts add-offline' veya 'accounts login' kullanın.", "No account. Use 'accounts add-offline' or 'accounts login'."))
        session = store.session_for(account, config.ms_client_id(settings))
    command = launcher.prepare_launch(inst, session, make_reporter(), server_host=host, server_port=port, dry_run=args.dry_run)
    print(command.describe(), flush=True)
    if args.dry_run:
        return 0
    finished, status = threading.Event(), [0]

    def on_exit(code: int) -> None:
        status[0] = code
        finished.set()

    game = launcher.start_game(command, lambda line: print(line, flush=True), on_exit, inst.id)
    try:
        finished.wait()
    except KeyboardInterrupt:
        game.stop()
        finished.wait(10)
    return status[0]


def cmd_java_list(args: argparse.Namespace) -> int:
    for build in javas.list_builds(args.vendor, args.major):
        print(f"{build.version:<16} {build.name}")
    return 0


def cmd_paths(_args: argparse.Namespace) -> int:
    for label, path in (
        ("data", paths.data_dir()),
        ("instances", paths.instances_dir()),
        ("libraries", paths.libraries_dir()),
        ("assets", paths.assets_dir()),
        ("java", paths.java_dir()),
        ("logs", paths.logs_dir()),
    ):
        print(f"{label:<10} {path}")
    return 0


def cmd_selftest(_args: argparse.Namespace) -> int:
    from . import selftest

    return selftest.run()


# ------------------------------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gtnh-launcher", description="GregTech: New Horizons launcher (run without arguments for the GUI).")
    p.add_argument("--version", action="version", version=f"GTNH Launcher {__version__}")
    p.add_argument("--lang", choices=i18n.LANGUAGES, help="message language (default: system language)")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    s = sub.add_parser("list", help="list GTNH versions")
    s.add_argument("--all", action="store_true", help="include beta/special versions")
    s.add_argument("--daily", action="store_true", help="list daily builds instead")
    s.set_defaults(func=cmd_list)

    sub.add_parser("instances", help="list installed versions").set_defaults(func=cmd_instances)

    s = sub.add_parser("install", help="install a GTNH version (id, 'latest' or 'daily')")
    s.add_argument("version")
    s.add_argument("--java8", action="store_true", help="install the legacy Java 8 pack")
    s.add_argument("--name", help="name of the new installation")
    s.set_defaults(func=cmd_install)

    s = sub.add_parser("update", help="install a newer version and carry your data over")
    s.add_argument("version")
    s.add_argument("--from", dest="source", required=True, help="old installation: its name/id, or any Prism/MultiMC instance folder")
    s.add_argument("--java8", action="store_true")
    s.add_argument("--name")
    s.add_argument("--optional", help="comma separated: " + ", ".join(i.id for i in OPTIONAL_ITEMS) + " (or 'all')")
    s.add_argument("--extra-mods", action="store_true", help="also carry over mods you added yourself")
    s.add_argument("--no-memory", action="store_true", help="do not carry over memory settings")
    s.add_argument("--jvm-args", action="store_true", help="carry over custom JVM arguments")
    s.add_argument("--force", action="store_true", help="allow skipping a major version")
    s.set_defaults(func=cmd_update)

    s = sub.add_parser("accounts", help="manage accounts")
    s.add_argument("action", choices=["list", "add-offline", "login", "remove", "use"])
    s.add_argument("target", nargs="?", help="player name (add-offline) or account name/id (remove, use)")
    s.set_defaults(func=cmd_accounts)

    s = sub.add_parser("launch", help="start the game")
    s.add_argument("instance", nargs="?", help="installation name/id (default: the current one)")
    s.add_argument("--account", help="account name/id (default: the current one)")
    s.add_argument("--server", help="join host[:port] on start")
    s.add_argument("--dry-run", action="store_true", help="only print the command line; download nothing")
    s.set_defaults(func=cmd_launch)

    s = sub.add_parser("java-list", help="list downloadable Java builds")
    s.add_argument("vendor", choices=list(javas.VENDORS))
    s.add_argument("major", type=int)
    s.set_defaults(func=cmd_java_list)

    sub.add_parser("paths", help="show where the launcher keeps its files").set_defaults(func=cmd_paths)
    sub.add_parser("selftest", help="check that this build works (no network needed)").set_defaults(func=cmd_selftest)
    return p


def run(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # consoles with legacy code pages must not crash on Turkish letters
    args = build_parser().parse_args(argv)
    i18n.set_language(args.lang or Settings().get("language") or i18n.detect_language())
    try:
        return int(args.func(args) or 0)
    except Cancelled:
        return 130
    except LauncherError as e:
        print(f"{bi('Hata', 'Error')}: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
