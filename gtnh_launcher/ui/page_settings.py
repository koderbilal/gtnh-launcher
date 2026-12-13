"""Settings page: language, behaviour, server address, Microsoft client ID, folders and the console."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from .. import __version__, i18n, paths, sysinfo
from ..i18n import t
from .widgets import Page, ScrollPage

LANG_NAMES = {"tr": "Türkçe", "en": "English"}


class SettingsPage(Page):
    title_key = "set_title"

    def __init__(self, app, scale: float):
        super().__init__(app, scale)
        px = self.px
        s = app.settings
        scroll = ScrollPage(self.body)
        scroll.pack(fill="both", expand=True)
        root = scroll.body

        def section(title: str) -> ttk.LabelFrame:
            box = ttk.LabelFrame(root, text=title)
            box.pack(fill="x", pady=(0, px(10)))
            return box

        general = section(t("set_general"))
        row = ttk.Frame(general)
        row.pack(fill="x", padx=px(12), pady=(px(10), px(4)))
        ttk.Label(row, text=t("set_language")).pack(side="left")
        self.lang_combo = ttk.Combobox(row, state="readonly", values=list(LANG_NAMES.values()), width=14)
        self.lang_combo.set(LANG_NAMES.get(i18n.get_language(), "English"))
        self.lang_combo.pack(side="left", padx=px(8))
        self.lang_combo.bind("<<ComboboxSelected>>", lambda _e: self._language_changed())
        self.v_hide = tk.BooleanVar(value=bool(s.get("hide_on_launch")))
        self.v_updates = tk.BooleanVar(value=bool(s.get("check_updates")))
        self.v_join = tk.BooleanVar(value=bool(s.get("join_server")))
        for text, var, key in (
            (t("set_hide"), self.v_hide, "hide_on_launch"),
            (t("set_updates"), self.v_updates, "check_updates"),
            (t("set_join"), self.v_join, "join_server"),
        ):
            ttk.Checkbutton(general, text=text, variable=var, command=lambda k=key, v=var: s.set(k, bool(v.get()))).pack(
                anchor="w", padx=px(12), pady=px(3)
            )
        ttk.Frame(general, height=px(6)).pack()

        server = section(t("set_server"))
        host, port = app.server_address()
        self.v_host = tk.StringVar(value=host)
        self.v_port = tk.StringVar(value=str(port))
        srow = ttk.Frame(server)
        srow.pack(fill="x", padx=px(12), pady=(px(10), px(4)))
        ttk.Label(srow, text=t("set_host")).pack(side="left")
        ttk.Entry(srow, textvariable=self.v_host, width=30).pack(side="left", padx=px(8))
        ttk.Label(srow, text=t("set_port")).pack(side="left", padx=(px(10), 0))
        ttk.Entry(srow, textvariable=self.v_port, width=7).pack(side="left", padx=px(8))
        ttk.Label(server, text=t("set_server_hint"), style="Muted.TLabel", wraplength=px(760), justify="left").pack(
            anchor="w", padx=px(12), pady=(0, px(10))
        )

        ms = section(t("set_ms"))
        self.v_client = tk.StringVar(value=str(s.get("ms_client_id") or ""))
        ttk.Entry(ms, textvariable=self.v_client).pack(fill="x", padx=px(12), pady=(px(10), px(4)))
        ttk.Label(ms, text=t("set_ms_hint"), style="Muted.TLabel", wraplength=px(760), justify="left").pack(
            anchor="w", padx=px(12), pady=(0, px(10))
        )

        ttk.Button(root, text=t("save"), style="Accent.TButton", command=self.save).pack(anchor="w", pady=(0, px(12)))

        files = section(t("set_files"))
        ttk.Label(files, text=str(paths.data_dir()), style="Muted.TLabel").pack(anchor="w", padx=px(12), pady=(px(10), px(6)))
        brow = ttk.Frame(files)
        brow.pack(fill="x", padx=px(12), pady=(0, px(10)))
        ttk.Button(brow, text=t("set_open_data"), command=lambda: sysinfo.open_folder(paths.data_dir())).pack(side="left")
        ttk.Button(brow, text=t("set_open_logs"), command=lambda: sysinfo.open_folder(paths.logs_dir())).pack(side="left", padx=px(8))
        ttk.Button(brow, text=t("set_console"), command=lambda: app.show_page("console")).pack(side="left")

        about = section(t("set_about"))
        ttk.Label(about, text=f"{app.branding['app_name']}  {__version__}").pack(anchor="w", padx=px(12), pady=(px(10), px(4)))
        repo = str(app.branding.get("repo") or "")
        if repo:
            link = tk.Label(about, text=f"github.com/{repo}", bg="#0b1220", fg="#6cb4ff", cursor="hand2")
            link.pack(anchor="w", padx=px(12), pady=(0, px(10)))
            link.bind("<Button-1>", lambda _e: webbrowser.open(f"https://github.com/{repo}"))

    def _language_changed(self) -> None:
        code = next((c for c, name in LANG_NAMES.items() if name == self.lang_combo.get()), "en")
        self.app.settings.set("language", code)
        i18n.set_language(code)
        app = self.app
        app.rebuild()  # destroys this page, so reopen a fresh one in the new language
        app.show_page("settings")

    def save(self) -> None:
        try:
            port = int(self.v_port.get() or 0)
            if not 0 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror(t("error"), t("set_bad_port"), parent=self)
            return
        host = self.v_host.get().strip()
        before = self.app.server_address()
        self.app.settings.update(server_host=host, server_port=port, ms_client_id=self.v_client.get().strip())
        if self.app.server_address() != before:
            self.app.home.build()  # the "currently active" badge depends on the server
            self.app.home.update_state()
        messagebox.showinfo(t("app_name"), t("saved"), parent=self)
