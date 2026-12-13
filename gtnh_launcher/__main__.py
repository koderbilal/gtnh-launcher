"""Entry point: no arguments starts the GUI, anything else is the command line interface."""

from __future__ import annotations

import os
import sys
import tempfile
import traceback
from typing import Optional, Sequence


def run_gui() -> int:
    try:
        from .ui.app import LauncherApp
    except ImportError as e:  # tkinter missing, usually on minimal Linux installs
        print(f"The graphical interface is unavailable ({e}). Install Tk (python3-tk) or use the command line.", file=sys.stderr)
        return 1
    import tkinter

    try:
        app = LauncherApp()
    except tkinter.TclError as e:
        print(f"Cannot open a window ({e}). Is a display available? The command line works without one: --help", file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 - a windowed build has no console: leave a log and tell the user
        _fatal(traceback.format_exc())
        return 1
    try:
        app.run()
    except Exception:  # noqa: BLE001
        _fatal(traceback.format_exc())
        return 1
    return 0


def _fatal(details: str) -> None:
    """Record an unexpected crash where the user can find it, and say so in a dialog when possible."""
    log = None
    try:
        from . import paths

        log = paths.logs_dir() / "launcher-crash.log"
        log.write_text(details, encoding="utf-8")
    except OSError:
        pass
    try:
        import tkinter
        from tkinter import messagebox

        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("GTNH Launcher", f"The launcher crashed.\n\n{details.strip().splitlines()[-1]}\n\nDetails: {log or 'see the console'}")
        root.destroy()
    except Exception:  # noqa: BLE001 - nothing more we can do
        pass


def smoke_test(args: Sequence[str]) -> int:
    """`--smoke-test [result-file]`: start the GUI with a throw-away data folder, visit every page, close it.

    A windowed Windows build has no console, so the result is also written to the optional file."""
    out = args[0] if args else None
    status, message = 0, "ok"
    with tempfile.TemporaryDirectory(prefix="gtnh-smoke-") as tmp:
        os.environ["GTNH_LAUNCHER_HOME"] = tmp
        os.environ.setdefault("GTNH_MANIFEST_URL", "http://127.0.0.1:9/none")  # never wait for the network
        os.environ.setdefault("GTNH_DAILY_URL", "http://127.0.0.1:9/none")
        try:
            from .ui import smoke

            smoke.run()
        except BaseException:  # noqa: BLE001 - this is the one place that must report everything
            status, message = 1, traceback.format_exc()
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(message + "\n")
    elif sys.stdout is not None:
        print(message)
    return status


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return run_gui()
    if args[0] == "--smoke-test":
        return smoke_test(args[1:])
    from . import cli

    return cli.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
