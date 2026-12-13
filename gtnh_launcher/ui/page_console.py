"""Console page: live output of the game (also saved under the logs folder)."""

from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk

from .. import paths, sysinfo
from ..i18n import t
from . import theme
from .widgets import Page

MAX_LINES = 5000


class ConsolePage(Page):
    title_key = "con_title"

    def __init__(self, app, scale: float):
        super().__init__(app, scale)
        px = self.px
        bar = self.head_right
        ttk.Button(bar, text=t("con_copy"), command=self.copy).pack(side="left", padx=px(4))
        ttk.Button(bar, text=t("con_clear"), command=self.clear).pack(side="left", padx=px(4))
        ttk.Button(bar, text=t("con_logs"), command=lambda: sysinfo.open_folder(paths.logs_dir())).pack(side="left", padx=px(4))
        self.stop_btn = ttk.Button(bar, text=t("con_stop"), style="Danger.TButton", command=self.stop_game)
        self.stop_btn.pack(side="left", padx=px(4))

        box = ttk.Frame(self.body)
        box.pack(fill="both", expand=True)
        self.text = tk.Text(box, wrap="none", state="disabled", font=("TkFixedFont", -px(12)))
        theme.style_text(self.text)
        scroll_y = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        scroll_x = ttk.Scrollbar(box, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_x.pack(side="bottom", fill="x")
        scroll_y.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("warn", foreground=theme.WARN)
        self.text.tag_configure("error", foreground="#ff8a80")

    def on_show(self, **kwargs) -> None:
        self.clear()
        self._write(list(self.app.game_log))
        if self._append not in self.app.log_listeners:
            self.app.log_listeners.append(self._append)
        self.stop_btn.config(state="normal" if self.app.game and self.app.game.running else "disabled")

    def on_hide(self) -> None:
        if self._append in self.app.log_listeners:
            self.app.log_listeners.remove(self._append)

    def _write(self, lines: list[str]) -> None:
        self.text.config(state="normal")
        for line in lines:
            low = line.lower()
            if re.search(r"\berror\b|exception|\bfatal\b", low):
                tag = "error"
            elif re.search(r"\bwarn(ing)?\b", low):
                tag = "warn"
            else:
                tag = ""
            self.text.insert("end", line + "\n", tag)
        extra = int(self.text.index("end-1c").split(".")[0]) - MAX_LINES
        if extra > 0:
            self.text.delete("1.0", f"{extra + 1}.0")
        self.text.see("end")
        self.text.config(state="disabled")

    def _append(self, line: str) -> None:
        self._write([line])
        self.stop_btn.config(state="normal" if self.app.game and self.app.game.running else "disabled")

    def clear(self) -> None:
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.config(state="disabled")

    def copy(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.text.get("1.0", "end-1c"))

    def stop_game(self) -> None:
        if self.app.game:
            self.app.game.stop()
