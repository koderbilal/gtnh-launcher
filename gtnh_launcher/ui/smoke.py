"""Headless-friendly UI exercise used by the tests and by `--smoke-test` of the packaged GUI build."""

from __future__ import annotations

import time

PAGES = ("account", "customize", "versions", "mods", "settings", "console")


def run(seconds: float = 1.0) -> None:
    """Open the main window, visit every page, let the event loop run briefly, then close. Raises on any error."""
    from .app import LauncherApp

    app = LauncherApp()
    errors: list[BaseException] = []
    app.root.report_callback_exception = lambda exc, val, tb: errors.append(val)  # type: ignore[assignment]
    try:
        end = time.monotonic() + seconds
        for name in PAGES:
            app.show_page(name)
            app.root.update()
        app.show_home()
        while time.monotonic() < end:
            app.root.update()
            time.sleep(0.02)
    finally:
        app.root.destroy()
    if errors:
        raise errors[0]
