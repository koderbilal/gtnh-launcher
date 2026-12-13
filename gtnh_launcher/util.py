"""Shared helpers: progress reporting, HTTP, downloads, platform detection."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import platform
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import __version__
from .i18n import bi

USER_AGENT = f"GTNH-Launcher/{__version__}"

_certifi_ctx: Optional[ssl.SSLContext] = None


def urlopen(req, timeout: float = 30):
    """urlopen that retries with the bundled certifi CA list when the OS store lacks a root
    (common on Windows: CERTIFICATE_VERIFY_FAILED / unable to get local issuer certificate)."""
    global _certifi_ctx
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.URLError as e:
        if not isinstance(e.reason, ssl.SSLCertVerificationError):
            raise
        try:
            import certifi
        except ImportError:
            raise e
        if _certifi_ctx is None:
            _certifi_ctx = ssl.create_default_context(cafile=certifi.where())
        return urllib.request.urlopen(req, timeout=timeout, context=_certifi_ctx)


class Cancelled(Exception):
    """Raised when the user cancels a running operation."""


class LauncherError(Exception):
    """A failure whose message can be shown to the user as is."""


class Reporter:
    """Thread-safe progress/log sink. The GUI and the CLI each provide callbacks."""

    def __init__(
        self,
        log: Optional[Callable[[str], None]] = None,
        progress: Optional[Callable[[str, Optional[float]], None]] = None,
    ):
        self._log = log or (lambda m: None)
        self._progress = progress or (lambda label, frac: None)
        self.cancel_event = threading.Event()

    def log(self, msg: str) -> None:
        self._log(msg)

    def progress(self, label: str, fraction: Optional[float] = None) -> None:
        self._progress(label, fraction)

    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()


def platform_info() -> tuple[str, str]:
    """Return (os, arch) using Adoptium-style names: windows/linux/mac, x64/aarch64."""
    if sys.platform.startswith("win"):
        os_name = "windows"
    elif sys.platform == "darwin":
        os_name = "mac"
    else:
        os_name = "linux"
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        arch = "aarch64"
    elif machine in ("amd64", "x86_64", "x64"):
        arch = "x64"
    elif machine in ("i386", "i686", "x86"):
        arch = "x86"
    else:
        arch = machine
    return os_name, arch


def _request(url: str, headers: Optional[dict] = None) -> urllib.request.Request:
    h = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if headers:
        h.update(headers)
    return urllib.request.Request(url, headers=h)


def fetch_bytes(url: str, timeout: float = 30, retries: int = 3, headers: Optional[dict] = None) -> bytes:
    last: Optional[Exception] = None
    for attempt in range(retries):
        try:
            with urlopen(_request(url, headers), timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise LauncherError(bi(f"İstek başarısız: {url} ({last})", f"Request failed: {url} ({last})"))


def fetch_json(url: str, timeout: float = 30, headers: Optional[dict] = None):
    return json.loads(fetch_bytes(url, timeout, headers=headers).decode("utf-8"))


def http_json(
    url: str,
    *,
    data: Optional[dict] = None,
    json_body: Any = None,
    headers: Optional[dict] = None,
    method: Optional[str] = None,
    timeout: float = 30,
) -> tuple[int, Any]:
    """Send one request; return (status, parsed JSON or None). HTTP error statuses are returned, not raised
    (the auth services report their reasons in the body of 4xx replies)."""
    h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    body: Optional[bytes] = None
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        h["Content-Type"] = "application/json"
    elif data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        h["Content-Type"] = "application/x-www-form-urlencoded"
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=body, headers=h, method=method or ("POST" if body is not None else "GET"))
    try:
        with urlopen(req, timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise LauncherError(bi(f"Ağ hatası: {url} ({e})", f"Network error: {url} ({e})"))
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else None
    except ValueError:
        parsed = None
    return status, parsed


def hash_file(path: Path, algo: str = "sha256") -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(
    url: str,
    dest: Path,
    reporter: Reporter,
    label: str = "",
    checksum: Optional[str] = None,
    algo: str = "sha256",
    retries: int = 4,
) -> Path:
    """Download with resume support (.part file), progress and optional checksum."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and checksum and hash_file(dest, algo) == checksum.lower():
        return dest
    part = dest.with_name(dest.name + ".part")
    last: Optional[Exception] = None
    for attempt in range(retries):
        reporter.check_cancel()
        have = part.stat().st_size if part.exists() else 0
        try:
            headers = {"Range": f"bytes={have}-"} if have else {}
            with urlopen(_request(url, headers), timeout=30) as resp:
                status = getattr(resp, "status", 200)
                length = int(resp.headers.get("Content-Length") or 0)
                if status == 206:
                    total = have + length
                    mode = "ab"
                else:
                    have, total, mode = 0, length, "wb"
                done = have
                with open(part, mode) as out:
                    while True:
                        reporter.check_cancel()
                        chunk = resp.read(1 << 18)
                        if not chunk:
                            break
                        out.write(chunk)
                        done += len(chunk)
                        reporter.progress(label, done / total if total else None)
            if total and done != total:
                raise ConnectionError(f"incomplete download ({done} of {total} bytes)")
            break
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:
                # Range not satisfiable: the partial file is complete only if the server says it has exactly that size
                if e.headers.get("Content-Range", "").rpartition("/")[2] == str(have):
                    break
                part.unlink(missing_ok=True)  # the remote file changed: start over
                last = e
                continue
            last = e
            if e.code in (403, 404):
                raise LauncherError(bi(f"Dosya bulunamadı: {url} (HTTP {e.code})", f"Not found: {url} (HTTP {e.code})"))
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
            last = e
        time.sleep(2 * (attempt + 1))
    else:
        raise LauncherError(bi(f"İndirme başarısız: {url} ({last})", f"Download failed: {url} ({last})"))

    if checksum and hash_file(part, algo) != checksum.lower():
        part.unlink(missing_ok=True)
        raise LauncherError(bi(f"Sağlama toplamı uyuşmuyor: {url}", f"Checksum mismatch: {url}"))
    replace_file(part, dest)
    return dest


@dataclass
class DownloadJob:
    url: str
    dest: Path
    sha1: Optional[str] = None
    size: Optional[int] = None


class VerifiedFiles:
    """Remembers which files were already checked against their SHA-1 (by size and modification time), so a
    launch does not re-hash hundreds of megabytes every time but a damaged or replaced file is still caught."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        data = read_json(path, {})
        self._data: dict[str, list[int]] = data if isinstance(data, dict) else {}
        self._dirty = False

    @staticmethod
    def _key(job: DownloadJob) -> str:
        return os.path.normcase(str(job.dest))

    def is_good(self, job: DownloadJob) -> bool:
        try:
            st = job.dest.stat()
        except OSError:
            return False
        if job.size is not None and st.st_size != job.size:
            return False
        if not job.sha1:
            return st.st_size > 0  # nothing to verify against
        stamp = [st.st_size, st.st_mtime_ns]
        with self._lock:
            if self._data.get(self._key(job)) == stamp:
                return True
        try:
            good = hash_file(job.dest, "sha1") == job.sha1.lower()
        except OSError:
            return False
        if good:
            with self._lock:
                self._data[self._key(job)] = stamp
                self._dirty = True
        return good

    def add(self, job: DownloadJob) -> None:
        try:
            st = job.dest.stat()
        except OSError:
            return
        with self._lock:
            self._data[self._key(job)] = [st.st_size, st.st_mtime_ns]
            self._dirty = True

    def save(self) -> None:
        with self._lock:
            if self._dirty:
                self._dirty = False
                try:
                    atomic_write_json(self.path, self._data)
                except OSError:
                    pass


def _download_one(job: DownloadJob, reporter: Reporter, on_bytes: Callable[[int], None], retries: int = 4) -> None:
    job.dest.parent.mkdir(parents=True, exist_ok=True)
    part = job.dest.with_name(job.dest.name + ".part")
    last: Optional[Exception] = None
    for attempt in range(retries):
        reporter.check_cancel()
        counted = 0
        try:
            sha1 = hashlib.sha1()
            with urlopen(_request(job.url), timeout=30) as resp, open(part, "wb") as out:
                while True:
                    reporter.check_cancel()
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    out.write(chunk)
                    sha1.update(chunk)
                    counted += len(chunk)
                    on_bytes(len(chunk))
            if job.sha1 and sha1.hexdigest() != job.sha1.lower():
                raise LauncherError(bi(f"Sağlama toplamı uyuşmuyor: {job.url}", f"Checksum mismatch: {job.url}"))
            if not job.sha1 and job.size is not None and counted != job.size:
                raise LauncherError(bi(f"Dosya boyutu uyuşmuyor: {job.url}", f"Size mismatch: {job.url}"))
            replace_file(part, job.dest)
            return
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (403, 404):
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, LauncherError, http.client.HTTPException) as e:
            last = e
        on_bytes(-counted)  # the attempt failed: take its bytes back so the progress bar stays honest
        part.unlink(missing_ok=True)
        time.sleep(min(2 ** attempt, 8))
    raise LauncherError(bi(f"İndirme başarısız: {job.url} ({last})", f"Download failed: {job.url} ({last})"))


def download_many(
    jobs: Iterable[DownloadJob],
    reporter: Reporter,
    label: str = "",
    workers: int = 12,
    verified: Optional[VerifiedFiles] = None,
) -> int:
    """Download several files in parallel, skipping those already present and intact. Returns how many were fetched."""
    unique: dict[str, DownloadJob] = {}
    for job in jobs:  # the same file can be listed more than once (identical game assets): fetch it once
        unique.setdefault(os.path.normcase(str(job.dest)), job)
    if verified is None:
        from . import paths

        verified = VerifiedFiles(paths.meta_dir() / "verified.json")
    todo = []
    for job in unique.values():
        reporter.check_cancel()
        if not verified.is_good(job):
            todo.append(job)
    verified.save()
    if not todo:
        return 0
    total = sum(j.size or 0 for j in todo)
    state = {"done": 0}
    lock = threading.Lock()
    last_report = [0.0]
    finished = [0]

    def on_bytes(n: int) -> None:
        with lock:
            state["done"] += n
            now = time.monotonic()
            if now - last_report[0] < 0.1:
                return
            last_report[0] = now
            frac = min(state["done"] / total, 1.0) if total else min(finished[0] / len(todo), 1.0)
        reporter.progress(label, frac)

    def run(job: DownloadJob) -> None:
        _download_one(job, reporter, on_bytes)
        verified.add(job)
        with lock:
            finished[0] += 1

    try:
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo)))) as pool:
            futures = [pool.submit(run, j) for j in todo]
            try:
                for f in futures:
                    f.result()
            except BaseException:
                for f in futures:
                    f.cancel()
                raise
    finally:
        verified.save()
    reporter.progress(label, 1.0)
    return len(todo)


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def replace_file(src: Path, dst: Path, attempts: int = 6) -> None:
    """Path.replace that retries briefly: on Windows an antivirus scan or the search indexer can hold a freshly
    written file for a moment and make the rename fail with "access denied"."""
    for attempt in range(attempts):
        try:
            src.replace(dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.25 * (attempt + 1))


def atomic_write_text(path: Path, text: str, private: bool = False) -> None:
    """Write via a temp file + rename so a crash never leaves a half-written file. `private` files (tokens) are
    created readable by their owner only, from the start: there is no moment when others could read them."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    if private and os.name != "nt":
        tmp.unlink(missing_ok=True)  # an older temp file could carry looser permissions
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        tmp.write_text(text, encoding="utf-8")
    replace_file(tmp, path)


def safe_join(root: Path, relative: str) -> Path:
    """`root / relative`, refusing absolute paths, drive letters and `..` that would leave `root`.

    File names inside downloaded metadata and archives are untrusted: this keeps a crafted one from reaching
    outside the folder the launcher manages."""
    base = Path(root)
    candidate = base / relative
    resolved_base = base.resolve()
    resolved = candidate.resolve()
    if resolved != resolved_base and resolved_base not in resolved.parents:
        raise LauncherError(bi(f"Güvensiz dosya yolu: {relative}", f"Unsafe file path: {relative}"))
    return candidate


def atomic_write_json(path: Path, data: Any, private: bool = False) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", private=private)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def win_short_path(path: str) -> str:
    """8.3 short form of a Windows path so Java copes with names outside the ANSI code page.

    Returns the input unchanged elsewhere, for ASCII-only paths, or when no short name exists."""
    if not sys.platform.startswith("win") or path.isascii():
        return path
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, len(buf))
        if 0 < n < len(buf) and buf.value.isascii():
            return buf.value
    except Exception:  # noqa: BLE001 - best effort
        pass
    return path
