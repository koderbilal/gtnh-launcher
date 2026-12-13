"""UI tests. They need a display: CI runs them under xvfb-run on Linux and natively on Windows."""

from __future__ import annotations

import time

import pytest

tk = pytest.importorskip("tkinter")


def _display_available() -> bool:
    try:
        root = tk.Tk()
    except tk.TclError:
        return False
    root.destroy()
    return True


pytestmark = pytest.mark.skipif(not _display_available(), reason="needs a display (run under xvfb-run)")

from gtnh_launcher import i18n, instances, paths  # noqa: E402
from gtnh_launcher.ui.app import LauncherApp  # noqa: E402

from conftest import write_gtnh_instance  # noqa: E402
from test_auth import services  # noqa: E402,F401  (fixture: fake Microsoft / Xbox / Minecraft services)
from test_packs import pack_server  # noqa: E402,F401  (fixture: a local GTNH download server)


@pytest.fixture
def messages(monkeypatch):
    """Replace the blocking message boxes by recorders."""
    from tkinter import messagebox

    seen: list[tuple[str, str]] = []
    for name in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(messagebox, name, lambda title, text, _n=name, **kw: seen.append((_n, str(text))))
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **kw: True)
    return seen


@pytest.fixture
def app():
    window = LauncherApp()
    yield window
    try:
        window.root.destroy()
    except tk.TclError:
        pass


def pump(window: LauncherApp, seconds: float = 0.2, until=None) -> bool:
    """Run the Tk event loop for a while; stop early (returning True) once `until()` holds."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        window.root.update()
        if until is not None and until():
            return True
        time.sleep(0.02)
    return bool(until()) if until is not None else False


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_every_page_opens_and_every_string_is_translated(lang, monkeypatch):
    from gtnh_launcher.ui import smoke

    monkeypatch.setenv("GTNH_LANG", lang)
    before = i18n.missing_keys()  # other tests may have recorded unknown keys on purpose
    smoke.run(0.2)
    assert i18n.get_language() == lang
    assert i18n.missing_keys() - before == set()


def test_switching_language_rebuilds_the_window(app):
    page = app.show_page("settings")
    page.lang_combo.set("Türkçe")
    page._language_changed()
    assert app.settings.get("language") == "tr" and i18n.get_language() == "tr"
    assert app.current_page == "settings" and app.pages["settings"] is not page  # a fresh page in the new language
    pump(app)


def test_microsoft_sign_in_adds_the_account(app, services, messages, monkeypatch):  # noqa: F811
    from gtnh_launcher.ui import dialogs

    opened: list[str] = []
    monkeypatch.setattr(dialogs.webbrowser, "open", lambda url: opened.append(url))
    app.settings.set("ms_client_id", "client-1")
    app.show_page("account").microsoft_login()
    assert pump(app, 25, until=lambda: any(a.is_microsoft for a in app.accounts.accounts))
    account = app.current_account()
    assert account is not None and account.name == "Steve" and account.is_microsoft
    assert opened == ["https://www.microsoft.com/link"]
    assert pump(app, 3, until=lambda: any("Steve" in text for _kind, text in messages))


def test_offline_account_and_removal(app, messages):
    page = app.show_page("account")
    page.name_var.set("ab")
    page.add_offline()
    assert messages and messages[-1][0] == "showerror" and not app.accounts.accounts
    page.name_var.set("Ayhan_K")
    page.add_offline()
    assert app.current_account().name == "Ayhan_K" and page.tree.get_children()
    page.tree.selection_set(page.tree.get_children()[0])
    page.remove_selected()
    assert not app.accounts.accounts and app.current_account() is None


def test_customize_saves_per_instance_settings(app, messages):
    inst_dir = write_gtnh_instance(paths.instances_dir(), "GT New Horizons 2.8.4")
    app.settings.set("current_instance", inst_dir.name)
    page = app.show_page("customize")
    page.v_max.set("5120")
    page.v_min.set("2048")
    page.v_jvm.set("-XX:+UseG1GC")
    page.v_width.set("1600")
    page.v_height.set("900")
    page.save()
    stored = instances.get_instance(inst_dir.name).settings
    assert (stored["memory_max"], stored["memory_min"], stored["jvm_args"], stored["width"]) == (5120, 2048, "-XX:+UseG1GC", 1600)

    page.v_min.set("9000")  # minimum above maximum is refused
    page.save()
    assert messages[-1][0] == "showerror" and instances.get_instance(inst_dir.name).settings["memory_min"] == 2048
    page.v_java_mode.set("custom")
    page.v_java.set("/does/not/exist/java")
    page.v_min.set("1024")
    page.save()
    assert messages[-1][0] == "showerror" and "Java" in messages[-1][1]
    page.reset()
    assert instances.get_instance(inst_dir.name).settings.get("java_path") == ""


def test_install_from_the_versions_page(app, pack_server, messages):  # noqa: F811
    app.versions = pack_server
    page = app.show_page("versions")
    page.install_tab.fill_versions()
    page.install_tab.tree.selection_set("1")  # 2.8.0 (the list is newest first)
    page.install_tab.run()
    assert app.busy
    assert pump(app, 20, until=lambda: instances.list_instances())
    assert pump(app, 5, until=lambda: not app.busy)
    inst = app.current_instance()
    assert inst is not None and inst.version == "2.8.0"
    assert messages and messages[-1][0] == "showinfo" and app.current_page is None  # back on the home screen


def test_play_asks_for_an_account_first(app, messages):
    write_gtnh_instance(paths.instances_dir(), "GT New Horizons 2.8.4")
    app.play()
    assert messages[-1][0] == "showinfo" and app.current_page == "account"


def test_play_without_any_version_opens_the_versions_page(app):
    app.play()
    assert app.current_page == "versions"


def test_mods_page_lists_the_installed_mods(app):
    import json
    import zipfile

    inst_dir = write_gtnh_instance(paths.instances_dir(), "GT New Horizons 2.8.4")
    with zipfile.ZipFile(inst_dir / ".minecraft" / "mods" / "gregtech-5.09.jar", "w") as zf:
        zf.writestr("mcmod.info", json.dumps([{"modid": "gregtech", "name": "GregTech", "version": "5.09"}]))
    page = app.show_page("mods")
    assert pump(app, 10, until=lambda: len(page.tree.get_children()) == 1)
    assert page.tree.item(page.tree.get_children()[0], "values")[0] == "GregTech"
    page.query.set("nothing-matches")
    assert not page.tree.get_children()


def test_console_shows_game_output_live(app):
    app.log("first line")
    page = app.show_page("console")
    app.log("[main/ERROR]: boom")
    text = page.text.get("1.0", "end")
    assert "first line" in text and "boom" in text
    app.show_home()
    app.log("after leaving")
    assert "after leaving" not in page.text.get("1.0", "end")  # the page stops listening when hidden


def test_one_failing_callback_does_not_stop_the_event_loop(app):
    errors = []
    app.root.report_callback_exception = lambda _exc, value, _tb: errors.append(str(value))  # type: ignore[assignment]

    def broken(_result, _error):
        raise RuntimeError("callback bug")

    done = []
    app.run_bg(lambda: 1, broken)
    app.run_bg(lambda: 2, lambda result, _error: done.append(result))
    assert pump(app, 5, until=lambda: done == [2])  # an event queued behind the broken one is still handled
    assert errors == ["callback bug"]
    app.run_bg(lambda: 3, lambda result, _error: done.append(result))
    assert pump(app, 5, until=lambda: done == [2, 3])  # and the loop keeps running afterwards
