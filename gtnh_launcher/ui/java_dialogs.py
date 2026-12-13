"""Java pickers: detect installed runtimes, or download one (vendor / major version / build)."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Callable

from .. import javas, paths
from ..i18n import t
from ..util import Reporter
from . import theme


class DetectDialog(tk.Toplevel):
    """Lists the Java runtimes found on this computer; clicking one picks it."""

    def __init__(self, app, found: list[javas.DetectedJava], on_pick: Callable[[Path], None]):
        super().__init__(app.root)
        self.found, self.on_pick = found, on_pick
        px = app.px
        self.title(t("java_detect_title"))
        self.configure(bg=theme.BG)
        theme.center_on(self, app.root, px(800), px(420))
        self.transient(app.root)
        theme.dark_titlebar(self)

        ttk.Label(self, text=t("java_detect_hint"), style="Muted.TLabel").pack(anchor="w", padx=px(14), pady=(px(14), px(6)))
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, padx=px(14))
        self.tree = ttk.Treeview(box, columns=("major", "version", "name", "path"), show="headings", selectmode="browse")
        for col, key, width in (
            ("major", "java_col_major", 70),
            ("version", "java_col_version", 110),
            ("name", "java_col_name", 180),
            ("path", "java_col_path", 380),
        ):
            self.tree.heading(col, text=t(key), anchor="w")
            self.tree.column(col, width=px(width), anchor="w")
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        for i, j in enumerate(found):
            self.tree.insert("", "end", iid=str(i), values=(f"Java {j.major}", j.version, j.name, str(j.exe)))
        self.tree.bind("<ButtonRelease-1>", self._clicked)
        self.tree.bind("<Return>", self._clicked)
        ttk.Button(self, text=t("cancel"), command=self.destroy).pack(anchor="e", padx=px(14), pady=px(12))
        theme.modal(self)

    def _clicked(self, _event=None) -> None:
        sel = self.tree.selection()
        if sel:
            exe = self.found[int(sel[0])].exe
            self.destroy()
            self.on_pick(exe)


class DownloadDialog(tk.Toplevel):
    """Vendor / major version / build table; downloads the chosen runtime into the launcher's java folder."""

    def __init__(self, app, recommended: list[int], on_pick: Callable[[Path], None]):
        super().__init__(app.root)
        self.app, self.recommended_majors, self.on_pick = app, recommended, on_pick
        px = app.px
        self.title(t("java_dialog_title"))
        self.configure(bg=theme.BG)
        theme.center_on(self, app.root, px(860), px(500))
        self.transient(app.root)
        theme.dark_titlebar(self)
        self.builds: list[javas.JavaBuild] = []
        self.vendor_keys = list(javas.VENDORS)
        self.vendor = self.vendor_keys[1]
        self.majors: list[int] = []
        self._shown_majors: list[int] = []
        self._gen = 0

        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=px(8), pady=px(8))
        ttk.Label(left, text=t("java_vendor_hdr")).pack(anchor="w")
        self.vendor_list = tk.Listbox(left, exportselection=False, width=16, height=6)
        for key in self.vendor_keys:
            self.vendor_list.insert("end", javas.VENDORS[key])
        self.vendor_list.pack(fill="y")
        self.vendor_list.bind("<<ListboxSelect>>", lambda _e: self._vendor_changed())

        mid = ttk.Frame(self)
        mid.pack(side="left", fill="y", pady=px(8))
        ttk.Label(mid, text=t("java_major_hdr")).pack(anchor="w")
        self.major_list = tk.Listbox(mid, exportselection=False, width=12)
        self.major_list.pack(fill="y", expand=True)
        self.major_list.bind("<<ListboxSelect>>", lambda _e: self._major_changed())
        self.major_search = tk.StringVar()
        ttk.Entry(mid, textvariable=self.major_search, width=12).pack(fill="x", pady=(px(4), 0))
        self.major_search.trace_add("write", lambda *_: self._fill_majors())

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True, padx=px(8), pady=px(8))
        self.tree = ttk.Treeview(right, columns=("version", "name", "released", "type"), show="headings", selectmode="browse")
        for col, key, width in (
            ("version", "java_col_version", 90),
            ("name", "java_col_name", 260),
            ("released", "java_col_released", 90),
            ("type", "java_col_type", 50),
        ):
            self.tree.heading(col, text=t(key), anchor="w")
            self.tree.column(col, width=px(width))
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sel_changed())
        self.status = ttk.Label(right, text="")
        self.status.pack(anchor="w")
        self.search = tk.StringVar()
        ttk.Entry(right, textvariable=self.search).pack(fill="x", pady=(px(4), 0))
        self.search.trace_add("write", lambda *_: self._fill_builds())

        bottom = ttk.Frame(right)
        bottom.pack(fill="x", pady=(px(8), 0))
        ttk.Button(bottom, text=t("refresh"), command=self._vendor_changed).pack(side="left")
        self.only_recommended = tk.BooleanVar(value=True)
        ttk.Checkbutton(bottom, text=t("recommended"), variable=self.only_recommended, command=self._fill_majors).pack(
            side="left", padx=px(8)
        )
        ttk.Button(bottom, text=t("cancel"), command=self.destroy).pack(side="right")
        self.dl_btn = ttk.Button(bottom, text=t("download"), command=self._download, state="disabled")
        self.dl_btn.pack(side="right", padx=px(6))

        self.vendor_list.selection_set(1)  # Adoptium: what most people want
        self._vendor_changed()

    def _alive(self) -> bool:
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    # --- data loading (asynchronous so the window stays responsive)
    def _vendor_changed(self) -> None:
        sel = self.vendor_list.curselection()
        if not sel:
            return
        self.vendor = self.vendor_keys[sel[0]]
        self._gen += 1
        gen = self._gen
        self.status.config(text="…")
        self.major_list.delete(0, "end")
        self.tree.delete(*self.tree.get_children())
        vendor = self.vendor

        def done(result, error):
            if gen != self._gen or not self._alive():
                return
            self.status.config(text="")
            self.majors = [] if error else list(result)  # type: ignore[arg-type]
            self._fill_majors()

        self.app.run_bg(lambda: javas.list_majors(vendor), done)

    def _fill_majors(self) -> None:
        wanted = self.recommended_majors
        shown = [m for m in self.majors if not self.only_recommended.get() or not wanted or m in wanted]
        needle = self.major_search.get().strip()
        if needle:
            shown = [m for m in shown if needle in str(m)]
        self.major_list.delete(0, "end")
        for m in shown:
            self.major_list.insert("end", f"Java {m}")
        self._shown_majors = shown
        if shown:
            self.major_list.selection_set(0)
            self._major_changed()
        else:
            self.tree.delete(*self.tree.get_children())

    def _major_changed(self) -> None:
        sel = self.major_list.curselection()
        if not sel:
            return
        major = self._shown_majors[sel[0]]
        self._gen += 1
        gen = self._gen
        self.status.config(text="…")
        self.dl_btn.config(state="disabled")
        vendor = self.vendor

        def done(result, error):
            if gen != self._gen or not self._alive():
                return
            self.status.config(text="")
            self.builds = [] if error else list(result)  # type: ignore[arg-type]
            self._fill_builds()

        self.app.run_bg(lambda: javas.list_builds(vendor, major), done)

    def _fill_builds(self) -> None:
        self.tree.delete(*self.tree.get_children())
        needle = self.search.get().strip().lower()
        for i, b in enumerate(self.builds):
            if needle and needle not in f"{b.version} {b.name}".lower():
                continue
            self.tree.insert("", "end", iid=str(i), values=(b.version, b.name, b.released, b.kind))
        if not self.builds:
            self.status.config(text=t("no_builds"))

    def _sel_changed(self) -> None:
        self.dl_btn.config(state="normal" if self.tree.selection() else "disabled")

    def _download(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        build = self.builds[int(sel[0])]
        on_pick = self.on_pick
        app = self.app
        self.destroy()

        def work(reporter: Reporter):
            return javas.install_java(build, paths.java_dir(), reporter)

        def done(exe):
            app.log(t("java_ready", path=exe))
            on_pick(exe)  # type: ignore[arg-type]

        app.start_task(t("java_downloading", v=build.version), work, done)
