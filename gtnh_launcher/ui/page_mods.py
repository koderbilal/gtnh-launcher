"""Mods page: the mods installed in the selected instance."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Optional

from .. import sysinfo
from ..i18n import t
from ..instances import Instance
from ..modlist import ModInfo, scan_mods
from ..util import human_size
from .widgets import Page


class ModsPage(Page):
    title_key = "mods_title"

    def __init__(self, app, scale: float):
        super().__init__(app, scale)
        px = self.px
        self.inst: Optional[Instance] = None
        self.mods: list[ModInfo] = []
        self._gen = 0
        self._scanning = False

        ttk.Button(self.head_right, text=t("open_folder"), command=self.open_folder).pack(side="right")
        top = ttk.Frame(self.body)
        top.pack(fill="x")
        ttk.Label(top, text=t("search")).pack(side="left")
        self.query = tk.StringVar()
        ttk.Entry(top, textvariable=self.query, width=32).pack(side="left", padx=px(8))
        self.query.trace_add("write", lambda *_: self._fill())
        self.count = ttk.Label(top, text="", style="Muted.TLabel")
        self.count.pack(side="left", padx=px(12))

        box = ttk.Frame(self.body)
        box.pack(fill="both", expand=True, pady=(px(10), 0))
        self.tree = ttk.Treeview(box, columns=("name", "version", "file", "size"), show="headings", selectmode="browse")
        for col, key, width, anchor in (
            ("name", "mods_col_name", 280, "w"),
            ("version", "mods_col_version", 130, "w"),
            ("file", "mods_col_file", 340, "w"),
            ("size", "mods_col_size", 90, "e"),
        ):
            self.tree.heading(col, text=t(key), anchor=anchor)
            self.tree.column(col, width=px(width), anchor=anchor)
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")

    def on_show(self, **kwargs) -> None:
        self.reload()

    def reload(self) -> None:
        inst = self.inst = self.app.current_instance()
        self.query.set("")
        if inst is None:
            self.mods = []
            self._fill()
            self.count.config(text=t("home_not_installed"))
            return
        self._gen += 1
        gen = self._gen
        self._scanning = True
        self.count.config(text=t("mods_scanning"))

        def done(result, error):
            if gen != self._gen:
                return
            self._scanning = False
            self.mods = [] if error else list(result)  # type: ignore[arg-type]
            self._fill()

        self.app.run_bg(lambda: scan_mods(inst.mods_dir), done)

    def _fill(self) -> None:
        self.tree.delete(*self.tree.get_children())
        needle = self.query.get().strip().lower()
        shown = 0
        for i, m in enumerate(self.mods):
            if needle and needle not in f"{m.name} {m.file} {m.modid}".lower():
                continue
            name = m.name + (f"  (+{m.extra_mods})" if m.extra_mods else "") + ("" if m.enabled else f"  [{t('mods_disabled')}]")
            self.tree.insert("", "end", iid=str(i), values=(name, m.version, m.file, human_size(m.size)))
            shown += 1
        if self.inst is not None and not self._scanning:
            self.count.config(text=t("mods_count", n=shown, total=len(self.mods)))

    def open_folder(self) -> None:
        if self.inst:
            sysinfo.open_folder(self.inst.mods_dir)
