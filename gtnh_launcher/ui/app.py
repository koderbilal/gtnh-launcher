"""Main window: home screen artwork, sidebar, navigation, background tasks and the play flow."""

from __future__ import annotations

import queue
import sys
import threading
import time
import tkinter as tk
import traceback
import webbrowser
from collections import deque
from tkinter import messagebox
from typing import Callable, Optional

from PIL import Image, ImageDraw, ImageTk

from .. import __version__, branding, config, i18n, launcher, paths
from ..auth.accounts import Account, AccountStore
from ..config import Settings
from ..i18n import t
from ..instances import Instance, get_instance, list_instances
from ..mc.launch import GameProcess
from ..server_status import ping
from ..util import Cancelled, LauncherError, Reporter
from ..versions import GtnhVersion, fetch_daily_versions, fetch_versions
from . import render, theme
from .widgets import CanvasButton, Page, TaskBar, Tooltip

BASE_W, BASE_H = 1280, 720
SIDEBAR_W = 106


def enable_dpi_awareness() -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:  # noqa: BLE001
                pass


def hex_rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


class LauncherApp:
    def __init__(self, settings: Optional[Settings] = None, accounts: Optional[AccountStore] = None) -> None:
        enable_dpi_awareness()
        self.settings = settings or Settings()
        self.accounts = accounts or AccountStore()
        self.branding = branding.load()
        i18n.set_language(self.settings.get("language") or i18n.detect_language())

        self.root = tk.Tk()
        self.root.report_callback_exception = self._report_exception
        self.scale = self._compute_scale()
        self.W, self.H = round(BASE_W * self.scale), round(BASE_H * self.scale)
        self.sidebar_w = round(SIDEBAR_W * self.scale)
        self.font_family = theme.apply_dark(self.root, self.scale)
        self.title_family = theme.title_family(self.root)
        self.root.title(self.branding["window_title"])
        self.root.geometry(f"{self.W}x{self.H}")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self._set_icon()

        self.versions: list[GtnhVersion] = []
        self.dailies: list[GtnhVersion] = []
        self.daily_error = ""
        self.update_notice = ""
        self.game: Optional[GameProcess] = None
        self.game_log: deque[str] = deque(maxlen=4000)
        self.log_listeners: list[Callable[[str], None]] = []
        self._events: "queue.Queue[tuple]" = queue.Queue()
        self._callbacks: dict[int, Callable] = {}
        self._cb_id = 0
        self._busy = False
        self._reporter: Optional[Reporter] = None
        self._backdrop: Optional[Image.Image] = None

        self.canvas = tk.Canvas(self.root, width=self.W, height=self.H, highlightthickness=0, bd=0, bg="#050914")
        self.canvas.place(x=0, y=0)
        self.tooltip = Tooltip(self.root)
        self.pages: dict[str, Page] = {}
        self.current_page: Optional[str] = None
        self.taskbar = TaskBar(self.root, self._cancel_task, self.scale)
        self.home = HomeView(self)
        self.home.build()

        self.root.after(80, self._pump)
        self.root.after(200, self._startup)

    # ------------------------------------------------------------------ setup helpers
    def px(self, n: float) -> int:
        return max(1, round(n * self.scale))

    def _compute_scale(self) -> float:
        try:
            dpi_scale = self.root.winfo_fpixels("1i") / 96.0
        except tk.TclError:
            dpi_scale = 1.0
        fit = min((self.root.winfo_screenwidth() - 24) / BASE_W, (self.root.winfo_screenheight() - 96) / BASE_H)
        return round(max(0.55, min(dpi_scale, fit, 2.5)) * 20) / 20

    def _set_icon(self) -> None:
        try:
            icon = render.load_app_icon(128, self.branding.get("logo", ""))
            self._icon_photo = ImageTk.PhotoImage(icon)
            self.root.iconphoto(True, self._icon_photo)
        except Exception:  # noqa: BLE001 - cosmetic
            pass

    def _startup(self) -> None:
        self.reload_versions()
        repo = self.branding.get("repo", "")
        if self.settings.get("check_updates") and repo:
            from .. import updatecheck

            def done(result, error):
                if result:
                    self.update_notice = t("launcher_update", v=result.tag)
                    self.home.update_state()

            self.run_bg(lambda: updatecheck.check(repo), done)

    def run(self) -> None:
        self.root.mainloop()

    def _report_exception(self, exc_type, exc, tb) -> None:
        """A windowed build has no console, so errors inside callbacks would vanish: keep them in the
        console page and in a log file."""
        text = "".join(traceback.format_exception(exc_type, exc, tb)).rstrip()
        self.log(text)
        try:
            with open(paths.logs_dir() / "launcher-errors.log", "a", encoding="utf-8") as f:
                f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}  GTNH Launcher {__version__}\n{text}\n\n")
        except OSError:
            pass

    def quit(self) -> None:
        if self.game and self.game.running:
            if not messagebox.askyesno(t("warning"), t("quit_while_playing"), parent=self.root):
                return
        self.root.destroy()

    # ------------------------------------------------------------------ data access
    def client_id(self) -> str:
        return config.ms_client_id(self.settings)

    def server_address(self) -> tuple[str, int]:
        host = str(self.settings.get("server_host") or self.branding.get("server", {}).get("host") or "")
        port = int(self.settings.get("server_port") or self.branding.get("server", {}).get("port") or 25565)
        return host, port

    def current_instance(self) -> Optional[Instance]:
        inst = get_instance(str(self.settings.get("current_instance") or ""))
        if inst:
            return inst
        found = list_instances()
        if found:
            self.settings.set("current_instance", found[0].id)
            return found[0]
        return None

    def set_instance(self, inst: Instance) -> None:
        self.settings.set("current_instance", inst.id)
        self.home.update_state()

    def current_account(self) -> Optional[Account]:
        acc = self.accounts.get(str(self.settings.get("current_account") or ""))
        if acc:
            return acc
        if self.accounts.accounts:
            self.settings.set("current_account", self.accounts.accounts[0].id)
            return self.accounts.accounts[0]
        return None

    def set_account(self, account: Optional[Account]) -> None:
        self.settings.set("current_account", account.id if account else "")
        self.home.refresh_account()

    # ------------------------------------------------------------------ versions
    def reload_versions(self) -> None:
        def work():
            versions = fetch_versions()
            try:
                return versions, fetch_daily_versions(), ""
            except LauncherError as e:  # daily builds are optional; keep the normal list usable
                return versions, [], str(e)

        def done(result, error):
            if error:
                self.log(f"{t('error')}: {error}")
                return
            self.versions, self.dailies, self.daily_error = result
            self.home.update_state()
            for page in self.pages.values():
                if hasattr(page, "versions_loaded"):
                    page.versions_loaded()

        self.run_bg(work, done)

    def latest_stable(self) -> Optional[GtnhVersion]:
        return next((v for v in self.versions if v.is_stable), None)

    def visible_versions(self, show_beta: bool, show_daily: bool) -> list[GtnhVersion]:
        vs = [v for v in self.versions if v.is_stable or show_beta]
        if show_daily:
            vs = sorted(vs + self.dailies, key=lambda v: v.release_date, reverse=True)
        return vs

    def confirm_daily(self, v: GtnhVersion, parent: tk.Misc) -> bool:
        return not v.is_daily or messagebox.askyesno(t("warning"), t("daily_confirm", v=v.id), parent=parent)

    # ------------------------------------------------------------------ background work
    def run_bg(self, work: Callable[[], object], done: Callable[[object, Optional[BaseException]], None]) -> None:
        """Run `work` in a thread; `done(result, error)` is called on the Tk thread."""
        self._cb_id += 1
        cid = self._cb_id
        self._callbacks[cid] = done

        def runner() -> None:
            try:
                self._events.put(("result", cid, work(), None))
            except BaseException as e:  # noqa: BLE001 - surfaced to the UI
                self._events.put(("result", cid, None, e))

        threading.Thread(target=runner, daemon=True).start()

    @property
    def busy(self) -> bool:
        return self._busy

    def start_task(
        self,
        title: str,
        work: Callable[[Reporter], object],
        done: Callable[[object], None],
        failed: Optional[Callable[[BaseException], None]] = None,
    ) -> bool:
        """Run a long operation with the progress bar visible. Only one at a time."""
        if self._busy:
            return False
        self._busy = True
        self.taskbar.start(title)
        self.taskbar.place(x=self.sidebar_w + self.px(60), y=self.H - self.px(124), width=self.W - self.sidebar_w - self.px(120))
        self.taskbar.lift()
        self.home.update_state()
        reporter = Reporter(
            log=lambda m: self._events.put(("log", m)),
            progress=lambda label, frac: self._events.put(("progress", label, frac)),
        )
        self._reporter = reporter

        def finished(result: object, error: Optional[BaseException]) -> None:
            self._busy = False
            self.taskbar.place_forget()
            self.home.update_state()
            if isinstance(error, Cancelled):
                self.log(t("cancelled"))
            elif error is not None:
                self.log(f"{t('error')}: {error}")
                if failed:
                    failed(error)
                else:
                    messagebox.showerror(t("error"), str(error), parent=self.root)
            else:
                done(result)

        self.run_bg(lambda: work(reporter), finished)
        return True

    def _cancel_task(self) -> None:
        if self._reporter:
            self._reporter.cancel_event.set()
            self.taskbar.cancel.state(["disabled"])

    def _pump(self) -> None:
        try:
            for _ in range(200):
                try:
                    ev = self._events.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle_event(ev)
                except Exception:  # noqa: BLE001 - one failing callback must not stop the whole event loop
                    self.root.report_callback_exception(*sys.exc_info())
        finally:
            try:
                self.root.after(60, self._pump)
            except tk.TclError:  # the window is already gone
                pass

    def _handle_event(self, ev: tuple) -> None:
        kind = ev[0]
        if kind == "log":
            self.log(ev[1])
        elif kind == "progress":
            self.taskbar.update_progress(ev[1], ev[2])
        elif kind == "result":
            _, cid, result, error = ev
            cb = self._callbacks.pop(cid, None)
            if cb:
                cb(result, error)
        elif kind == "game_line":
            self.log(ev[1], game=True)
        elif kind == "game_exit":
            self._game_exited(ev[1])

    def log(self, msg: str, game: bool = False) -> None:
        self.game_log.append(msg)
        for listener in list(self.log_listeners):
            try:
                listener(msg)
            except tk.TclError:
                self.log_listeners.remove(listener)

    # ------------------------------------------------------------------ navigation
    def _page_class(self, name: str):
        from .page_account import AccountPage
        from .page_console import ConsolePage
        from .page_customize import CustomizePage
        from .page_mods import ModsPage
        from .page_settings import SettingsPage
        from .page_versions import VersionsPage

        return {
            "account": AccountPage,
            "customize": CustomizePage,
            "versions": VersionsPage,
            "mods": ModsPage,
            "settings": SettingsPage,
            "console": ConsolePage,
        }[name]

    def show_page(self, name: str, **kwargs) -> Page:
        if self.current_page and self.current_page in self.pages:
            self.pages[self.current_page].on_hide()
            self.pages[self.current_page].place_forget()
        page = self.pages.get(name)
        if page is None:
            page = self.pages[name] = self._page_class(name)(self, self.scale)
        page.place(x=self.sidebar_w, y=0, width=self.W - self.sidebar_w, height=self.H)
        page.lift()
        self.taskbar.lift()
        self.current_page = name
        page.on_show(**kwargs) if kwargs else page.on_show()
        return page

    def show_home(self) -> None:
        if self.current_page and self.current_page in self.pages:
            self.pages[self.current_page].on_hide()
            self.pages[self.current_page].place_forget()
        self.current_page = None
        self.home.update_state()

    def rebuild(self) -> None:
        """Re-create everything after a language/branding change."""
        for page in self.pages.values():
            page.destroy()
        self.pages.clear()
        self.current_page = None
        self._backdrop = None
        self.branding = branding.load()
        self.root.title(self.branding["window_title"])
        self.home.build()

    def page_backdrop(self) -> Image.Image:
        """Blurred, dimmed wallpaper cropped to the area right of the sidebar (cached; shared by all pages)."""
        if self._backdrop is None:
            full = render.load_background(self.W, self.H, self.branding.get("background", ""))
            self._backdrop = render.dimmed(full).crop((self.sidebar_w, 0, self.W, self.H))
        return self._backdrop

    # ------------------------------------------------------------------ playing
    def play(self) -> None:
        if self.busy or (self.game and self.game.running):
            return
        inst = self.current_instance()
        if inst is None:
            self.show_page("versions")
            return
        account = self.current_account()
        if account is None:
            messagebox.showinfo(t("app_name"), t("need_account"), parent=self.root)
            self.show_page("account")
            return
        host, port = self.server_address()
        join = bool(self.settings.get("join_server") and host)

        def work(reporter: Reporter):
            reporter.progress(t("signing_in"), None)
            session = self.accounts.session_for(account, self.client_id())
            return launcher.prepare_launch(
                inst, session, reporter, server_host=host if join else "", server_port=port
            )

        def done(command):
            self.log(t("launching", name=inst.name))
            self.log(command.describe())  # type: ignore[attr-defined]
            try:
                self.game = launcher.start_game(
                    command,  # type: ignore[arg-type]
                    lambda line: self._events.put(("game_line", line)),
                    lambda code: self._events.put(("game_exit", code)),
                    inst.id,
                )
            except LauncherError as e:
                messagebox.showerror(t("error"), str(e), parent=self.root)
                return
            self.home.update_state()
            if self.settings.get("hide_on_launch"):
                self.root.withdraw()

        self.start_task(t("preparing_title", name=inst.name), work, done)

    def _game_exited(self, code: int) -> None:
        self.game = None
        self.root.deiconify()
        self.root.lift()
        self.home.update_state()
        if code != 0:
            if messagebox.askyesno(t("error"), t("game_crashed", code=code), parent=self.root):
                self.show_page("console")

    # ------------------------------------------------------------------ misc
    def open_link(self, key: str) -> None:
        url = str(self.branding.get("links", {}).get(key) or "")
        if url:
            webbrowser.open(url)


class HomeView:
    """The artwork screen drawn on the main canvas (as in the reference design)."""

    SIDEBAR_ICON_CENTERS = (219, 317, 415, 513, 611)

    def __init__(self, app: LauncherApp):
        self.app = app
        self.c = app.canvas
        self._photos: list[ImageTk.PhotoImage] = []
        self._icon_items: list[dict] = []
        self.active_count: Optional[int] = None
        self._head_photo: Optional[ImageTk.PhotoImage] = None
        self._ping_job: Optional[str] = None

    # ------------------------------------------------------------------ building
    def build(self) -> None:
        app, c = self.app, self.c
        px = app.px
        c.delete("all")
        self._photos.clear()
        self._icon_items.clear()
        if self._ping_job:
            app.root.after_cancel(self._ping_job)
            self._ping_job = None
        W, H = app.W, app.H

        bg = render.load_background(W, H, app.branding.get("background", ""))
        sidebar = (0, 0, app.sidebar_w, H)
        bg = render.glass(bg, sidebar, 0, tint=(5, 10, 20), alpha=0.80, blur=14, border=None)
        d = ImageDraw.Draw(bg)
        d.line((app.sidebar_w - 1, 0, app.sidebar_w - 1, H), fill=(38, 50, 74))
        pill = (px(11), px(170), px(95), px(680))
        bg = render.glass(bg, pill, (pill[2] - pill[0]) / 2, tint=(16, 30, 54), alpha=0.80, blur=12)
        host, _ = app.server_address()
        self.has_active = bool(host)
        if self.has_active:
            bg = render.glass(bg, (px(156), px(45), px(336), px(105)), px(18), tint=(18, 32, 56), alpha=0.74, blur=12)
        bg = render.scrim(bg, (px(150), px(270), px(760), px(470)), alpha=0.32, blur=px(50))
        self._add_photo(bg, 0, 0)

        # logo
        logo = render.load_logo(px(74), app.branding.get("logo", ""))
        self._add_photo(logo, px(53) - logo.width // 2, px(80) - logo.height // 2)

        # sidebar icons
        size = px(34)
        icons = [
            ("account", render.icon_person(size), t("tip_account"), lambda: app.show_page("account"), True),
            ("discord", render.icon_discord(size), t("tip_discord"), lambda: app.open_link("discord"), bool(app.branding["links"].get("discord"))),
            ("youtube", render.icon_youtube(size), t("tip_youtube"), lambda: app.open_link("youtube"), bool(app.branding["links"].get("youtube"))),
            ("kick", render.icon_kick(size), t("tip_kick"), lambda: app.open_link("kick"), bool(app.branding["links"].get("kick"))),
            ("settings", render.icon_gear(size), t("tip_settings"), lambda: app.show_page("settings"), True),
        ]
        for (key, img, tip, command, enabled), cy in zip(icons, self.SIDEBAR_ICON_CENTERS):
            self._add_sidebar_icon(key, img, tip if enabled else t("link_not_set"), command, enabled, px(53), px(cy))

        # "currently active" badge
        fam = app.font_family
        if self.has_active:
            c.create_text(px(172), px(65), text=t("home_active"), anchor="w", fill="#9fb0cc", font=(fam, -px(13)))
            self.active_text = c.create_text(px(172), px(87), text="—", anchor="w", fill="#ffffff", font=(fam, -px(18), "bold"))
            app.root.after(400, self._poll_players)

        # player (top right)
        self.name_text = c.create_text(px(1106), px(95), text="", anchor="e", fill="#ffffff", font=(fam, -px(25), "bold"), tags=("player",))
        self.head_item = c.create_image(px(1126), px(50), anchor="nw", tags=("player",))
        c.tag_bind("player", "<Button-1>", lambda e: app.show_page("account"))
        c.tag_bind("player", "<Enter>", lambda e: c.configure(cursor="hand2"))
        c.tag_bind("player", "<Leave>", lambda e: c.configure(cursor=""))

        # hero text
        tfam = app.title_family
        x0 = px(196)
        shadow = c.create_text(x0 + px(3), px(313), text=app.branding["pack_title"], anchor="w", fill="#000000", font=(tfam, -px(58), "bold"))
        c.itemconfigure(shadow, stipple="gray50")
        c.create_text(x0, px(310), text=app.branding["pack_title"], anchor="w", fill="#ffffff", font=(tfam, -px(58), "bold"))
        self.info_items = self._outlined(x0, px(405), theme.AMBER, (fam, -px(16), "bold"))
        self.tagline_items = self._outlined(x0, px(437), "#b9c3d9", (fam, -px(16)))

        # buttons
        self.play_btn = CanvasButton(
            c, x0, px(480), px(160), px(54), t("home_play"), app.play,
            fill=theme.ACCENT, hover=theme.ACCENT_HOVER, down=theme.ACCENT_DOWN, font=(fam, -px(15), "bold"),
            icon=ImageTk.PhotoImage(render.icon_play(px(13))),
        )  # fmt: skip
        self.custom_btn = CanvasButton(
            c, x0 + px(180), px(480), px(170), px(54), t("home_customize"), lambda: app.show_page("customize"),
            fill=theme.SECONDARY, hover=theme.SECONDARY_HOVER, down="#16304a", font=(fam, -px(15), "bold"),
            icon=ImageTk.PhotoImage(render.icon_gear(px(17), (232, 238, 250))),
        )  # fmt: skip
        self.status_text = c.create_text(x0, px(558), text="", anchor="nw", fill="#8996b3", font=(fam, -px(14)), width=px(640))
        self.update_text = c.create_text(x0, px(584), text="", anchor="nw", fill=theme.WARN, font=(fam, -px(14), "bold"))
        c.tag_bind(self.update_text, "<Button-1>", lambda e: webbrowser.open(f"https://github.com/{app.branding.get('repo', '')}/releases"))
        self.mods_btn = CanvasButton(
            c, px(1059), px(646), px(134), px(38), t("home_mods"), lambda: app.show_page("mods"),
            fill="#243a54", hover="#2f4a6b", down="#1a2b40", font=(fam, -px(12), "bold"),
            icon=ImageTk.PhotoImage(render.icon_list(px(13))),
        )  # fmt: skip
        self.refresh_account()
        self.update_state()

    def _add_photo(self, image: Image.Image, x: int, y: int) -> int:
        photo = ImageTk.PhotoImage(image)
        self._photos.append(photo)
        return self.c.create_image(x, y, image=photo, anchor="nw")

    def _outlined(self, x: int, y: int, fill: str, font: tuple) -> list[int]:
        """Text with a thin dark outline so it stays readable over the bright parts of the wallpaper."""
        d = max(1, round(self.app.scale))
        items = [
            self.c.create_text(x + dx, y + dy, text="", anchor="w", fill="#000000", font=font)
            for dx, dy in ((d, d), (-d, d), (d, -d), (-d, -d))
        ]
        items.append(self.c.create_text(x, y, text="", anchor="w", fill=fill, font=font))
        return items

    def _set_text(self, items: list[int], text: str) -> None:
        for item in items:
            self.c.itemconfigure(item, text=text)

    def _add_sidebar_icon(self, key: str, icon: Image.Image, tip: str, command: Callable[[], None], enabled: bool, cx: int, cy: int) -> None:
        px = self.app.px
        size = icon.width
        halo = px(52)
        normal = Image.new("RGBA", (halo, halo), (0, 0, 0, 0))
        base_icon = icon if enabled else render.tinted(icon, 0.55)
        normal.alpha_composite(base_icon, ((halo - size) // 2, (halo - size) // 2))
        hover = Image.new("RGBA", (halo, halo), (0, 0, 0, 0))
        ring = Image.new("RGBA", (halo, halo), (255, 255, 255, 30 if enabled else 14))
        ring.putalpha(render.circle_mask(halo).point(lambda v: v * (30 if enabled else 14) // 255))
        hover.alpha_composite(ring)
        hover.alpha_composite(render.tinted(base_icon, 1.15), ((halo - size) // 2, (halo - size) // 2))
        p_normal, p_hover = ImageTk.PhotoImage(normal), ImageTk.PhotoImage(hover)
        self._photos += [p_normal, p_hover]
        tag = f"icon_{key}"
        item = self.c.create_image(cx, cy, image=p_normal, anchor="center", tags=(tag,))
        c = self.c

        def enter(e):
            c.itemconfigure(item, image=p_hover)
            c.configure(cursor="hand2" if enabled else "")
            self.app.tooltip.show_later(tip, e.x_root, e.y_root)

        def leave(_e):
            c.itemconfigure(item, image=p_normal)
            c.configure(cursor="")
            self.app.tooltip.hide()

        def click(_e):
            self.app.tooltip.hide()
            if enabled:
                command()

        c.tag_bind(tag, "<Enter>", enter)
        c.tag_bind(tag, "<Leave>", leave)
        c.tag_bind(tag, "<ButtonRelease-1>", click)
        self._icon_items.append({"key": key, "item": item})

    # ------------------------------------------------------------------ state
    def refresh_account(self) -> None:
        app = self.app
        acc = app.current_account()
        radius = app.px(14)
        size = app.px(90)
        self.c.itemconfigure(self.name_text, text=acc.name if acc else t("home_no_account"))
        self._set_head(render.default_head(size, radius))
        if acc:
            from ..auth.skins import fetch_skin_png

            def done(result, error):
                if not result or app.current_account() != acc:
                    return
                try:
                    self._set_head(render.head_from_skin(result, size, radius))
                except Exception:  # noqa: BLE001 - keep the default head
                    pass

            app.run_bg(lambda: fetch_skin_png(acc), done)

    def _set_head(self, image: Image.Image) -> None:
        self._head_photo = ImageTk.PhotoImage(image)
        self.c.itemconfigure(self.head_item, image=self._head_photo)

    def update_state(self) -> None:
        app = self.app
        inst = app.current_instance()
        busy = app.busy
        playing = bool(app.game and app.game.running)
        if playing:
            self.play_btn.set_text(t("home_running"))
        elif busy:
            self.play_btn.set_text(t("home_preparing"))
        else:
            self.play_btn.set_text(t("home_play") if inst else t("home_install"))
        self.play_btn.set_enabled(not busy and not playing)
        self.custom_btn.set_enabled(not busy)

        version = inst.version if inst and inst.version else None
        if version is None:
            latest = app.latest_stable()
            version = latest.id if latest else ""
        parts = ([f"GTNH {version}"] if version else ["GTNH"]) + list(app.branding.get("tags", []))
        self._set_text(self.info_items, "  /  ".join(parts))
        lang = i18n.get_language()
        tagline = app.branding.get("tagline", {})
        self._set_text(self.tagline_items, tagline.get(lang) or tagline.get("en", ""))
        if inst:
            mem = inst.memory_max
            java = str(inst.settings.get("java_path") or "") and t("java_custom") or t("java_auto")
            self.c.itemconfigure(self.status_text, text=f"{inst.name}   •   {mem // 1024 if mem % 1024 == 0 else mem / 1024:g} GB RAM   •   Java: {java}")
        else:
            self.c.itemconfigure(self.status_text, text=t("home_not_installed"))
        self.c.itemconfigure(self.update_text, text=app.update_notice)

    # ------------------------------------------------------------------ player count
    def set_active_count(self, count: Optional[int]) -> None:
        self.active_count = count
        if getattr(self, "active_text", None) is not None:
            self.c.itemconfigure(self.active_text, text="—" if count is None else str(count))

    def _poll_players(self) -> None:
        app = self.app
        host, port = app.server_address()
        if not host:
            return

        def done(result, error):
            self.set_active_count(result.online if result else None)

        app.run_bg(lambda: ping(host, port), done)
        self._ping_job = app.root.after(60_000, self._poll_players)
