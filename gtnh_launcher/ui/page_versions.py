"""Versions page: install a GTNH release, or update by carrying your data over into a newer one."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from .. import instances
from ..cfg import find_version_in_text
from ..external import find_external_instances
from ..i18n import t
from ..instances import default_instance_name, detect_variant, minecraft_dir
from ..update import OPTIONAL_ITEMS, MigrationOptions, detect_user_mods, present_items, update_instance
from ..util import Reporter
from ..versions import GtnhVersion, upgrade_skips_major
from . import theme
from .widgets import Page, TabView


class InstallTab(ttk.Frame):
    def __init__(self, parent: tk.Misc, app):
        super().__init__(parent)
        self.app = app
        px = app.px
        self._name_edited = False
        self._shown: list[GtnhVersion] = []

        top = ttk.Frame(self)
        top.pack(fill="both", expand=True, padx=px(6), pady=px(6))
        self.tree = ttk.Treeview(top, columns=("version", "date", "channel", "java"), show="headings", selectmode="browse", height=8)
        for col, key, width in (
            ("version", "col_version", 190),
            ("date", "col_date", 120),
            ("channel", "col_channel", 130),
            ("java", "col_java", 120),
        ):
            self.tree.heading(col, text=t(key), anchor="w")
            self.tree.column(col, width=px(width))
        scroll = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._selection_changed())

        opts = ttk.Frame(self)
        opts.pack(fill="x", padx=px(6))
        self.show_beta = tk.BooleanVar(value=bool(app.settings.get("show_beta")))
        self.show_daily = tk.BooleanVar(value=bool(app.settings.get("show_daily")))
        ttk.Checkbutton(opts, text=t("show_beta"), variable=self.show_beta, command=self._filters_changed).pack(side="left")
        ttk.Checkbutton(opts, text=t("show_daily"), variable=self.show_daily, command=self._daily_toggled).pack(side="left", padx=(px(10), 0))
        ttk.Button(opts, text=t("refresh"), command=app.reload_versions).pack(side="left", padx=px(10))
        ttk.Button(opts, text=t("changelog"), command=self._open_changelog).pack(side="left")
        self.status = ttk.Label(self, text="", style="Muted.TLabel")
        self.status.pack(anchor="w", padx=px(6), pady=(px(4), 0))

        vf = ttk.Frame(self)
        vf.pack(fill="x", padx=px(6), pady=(px(8), 0))
        ttk.Label(vf, text=t("variant")).pack(side="left")
        self.variant = tk.StringVar(value="modern")
        self.rb_modern = ttk.Radiobutton(vf, text=t("variant_modern"), value="modern", variable=self.variant, command=self._variant_changed)
        self.rb_java8 = ttk.Radiobutton(vf, text=t("variant_java8"), value="java8", variable=self.variant, command=self._variant_changed)
        self.rb_modern.pack(side="left", padx=px(8))
        self.rb_java8.pack(side="left")

        nf = ttk.Frame(self)
        nf.pack(fill="x", padx=px(6), pady=px(8))
        ttk.Label(nf, text=t("instance_name")).pack(side="left")
        self.name = tk.StringVar()
        entry = ttk.Entry(nf, textvariable=self.name)
        entry.pack(side="left", fill="x", expand=True, padx=px(8))
        entry.bind("<Key>", lambda _e: setattr(self, "_name_edited", True))

    # ------------------------------------------------------------------ list
    def _filters_changed(self) -> None:
        self.app.settings.update(show_beta=self.show_beta.get(), show_daily=self.show_daily.get())
        self.fill_versions()

    def _daily_toggled(self) -> None:
        if self.show_daily.get() and not self.app.dailies and self.app.daily_error:
            messagebox.showwarning(t("warning"), t("daily_unavailable", err=self.app.daily_error), parent=self)
        self._filters_changed()

    def fill_versions(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self._shown = self.app.visible_versions(self.show_beta.get(), self.show_daily.get())
        for i, v in enumerate(self._shown):
            self.tree.insert("", "end", iid=str(i), values=(v.id, v.release_date, t(f"channel_{v.channel}"), v.max_java))
        if self._shown:
            self.tree.selection_set("0")
            self.status.config(text="")
        else:
            self.status.config(text=t("versions_unavailable") if not self.app.versions else "")

    def selected(self) -> Optional[GtnhVersion]:
        sel = self.tree.selection()
        return self._shown[int(sel[0])] if sel and self._shown else None

    def _selection_changed(self) -> None:
        v = self.selected()
        if not v:
            return
        self.rb_modern.config(state="normal" if v.modern_url else "disabled")
        self.rb_java8.config(state="normal" if v.java8_url else "disabled")
        if self.variant.get() == "modern" and not v.modern_url:
            self.variant.set("java8")
        self._variant_changed()

    def _variant_changed(self) -> None:
        v = self.selected()
        if v and not self._name_edited:
            self.name.set(default_instance_name(v, self.variant.get()))

    def _open_changelog(self) -> None:
        v = self.selected()
        if v and v.changelog_url:
            webbrowser.open(v.changelog_url)

    # ------------------------------------------------------------------ go
    def run(self) -> None:
        v = self.selected()
        if not v:
            messagebox.showwarning(t("warning"), t("no_version"), parent=self)
            return
        if not self.app.confirm_daily(v, self):
            return
        variant = self.variant.get()
        name = self.name.get().strip() or default_instance_name(v, variant)

        def work(reporter: Reporter):
            return instances.install_instance(v, variant, name, reporter)

        def done(inst):
            self.app.set_instance(inst)  # type: ignore[arg-type]
            messagebox.showinfo(t("info"), t("done_install", name=inst.name), parent=self)  # type: ignore[attr-defined]
            self.app.show_home()

        self.app.start_task(t("installing_title", v=v.id), work, done)


@dataclass
class Source:
    label: str
    path: Path
    version: Optional[str]
    variant: str


class UpdateTab(ttk.Frame):
    def __init__(self, parent: tk.Misc, app):
        super().__init__(parent)
        self.app = app
        px = app.px
        self.sources: list[Source] = []
        self.browsed: list[Source] = []  # folders added with "Browse"
        self.extra_mods: list[str] = []
        self.selected_mods: list[str] = []
        self.stock_known = False
        self._name_edited = False
        self._targets: list[GtnhVersion] = []

        f = ttk.Frame(self)
        f.pack(fill="x", padx=px(6), pady=(px(8), 0))
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=t("update_instance")).grid(row=0, column=0, sticky="w")
        self.inst_combo = ttk.Combobox(f, state="readonly")
        self.inst_combo.grid(row=0, column=1, sticky="ew", padx=px(8))
        self.inst_combo.bind("<<ComboboxSelected>>", lambda _e: self._instance_changed())
        ttk.Button(f, text=t("browse"), command=self._browse_source).grid(row=0, column=2, sticky="w")
        self.detected = ttk.Label(f, text="", style="Muted.TLabel")
        self.detected.grid(row=1, column=1, sticky="w", padx=px(8))
        ttk.Label(f, text=t("target_version")).grid(row=2, column=0, sticky="w", pady=px(6))
        self.target_combo = ttk.Combobox(f, state="readonly")
        self.target_combo.grid(row=2, column=1, sticky="ew", padx=px(8))
        self.target_combo.bind("<<ComboboxSelected>>", lambda _e: self._target_changed())
        checks = ttk.Frame(f)
        checks.grid(row=3, column=1, sticky="w", padx=px(8))
        self.show_beta = tk.BooleanVar(value=bool(app.settings.get("show_beta")))
        self.show_daily = tk.BooleanVar(value=bool(app.settings.get("show_daily")))
        ttk.Checkbutton(checks, text=t("show_beta"), variable=self.show_beta, command=self._filters_changed).pack(side="left")
        ttk.Checkbutton(checks, text=t("show_daily"), variable=self.show_daily, command=self._filters_changed).pack(side="left", padx=(px(10), 0))

        self.warn = ttk.Label(self, text="", style="Warn.TLabel", wraplength=px(820), justify="left")
        self.warn.pack(fill="x", padx=px(6), pady=(px(4), 0))

        vf = ttk.Frame(self)
        vf.pack(fill="x", padx=px(6), pady=(px(4), 0))
        ttk.Label(vf, text=t("variant")).pack(side="left")
        self.variant = tk.StringVar(value="modern")
        ttk.Radiobutton(vf, text=t("variant_modern"), value="modern", variable=self.variant, command=self._target_changed).pack(side="left", padx=px(8))
        ttk.Radiobutton(vf, text=t("variant_java8"), value="java8", variable=self.variant, command=self._target_changed).pack(side="left")
        ttk.Label(vf, text="     " + t("instance_name")).pack(side="left")
        self.name = tk.StringVar()
        entry = ttk.Entry(vf, textvariable=self.name)
        entry.pack(side="left", fill="x", expand=True, padx=px(8))
        entry.bind("<Key>", lambda _e: setattr(self, "_name_edited", True))

        always = ttk.LabelFrame(self, text=t("always_group"))
        always.pack(fill="x", padx=px(6), pady=(px(10), px(2)))
        ttk.Label(always, text=t("always_text"), style="Muted.TLabel", wraplength=px(800), justify="left").pack(fill="x", padx=px(8), pady=px(6))

        opt = ttk.LabelFrame(self, text=t("optional_group"))
        opt.pack(fill="x", padx=px(6), pady=px(6))
        self.opt_vars: dict[str, tk.BooleanVar] = {}
        self.opt_checks: dict[str, ttk.Checkbutton] = {}
        for n, item in enumerate(OPTIONAL_ITEMS):
            var = tk.BooleanVar(value=False)
            cb = ttk.Checkbutton(opt, text=t(f"opt_{item.id}"), variable=var)
            cb.grid(row=n // 2, column=n % 2, sticky="w", padx=px(10), pady=px(2))
            self.opt_vars[item.id] = var
            self.opt_checks[item.id] = cb
        row = (len(OPTIONAL_ITEMS) + 1) // 2
        mods_row = ttk.Frame(opt)
        mods_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=px(10), pady=px(2))
        self.mods_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(mods_row, text=t("opt_mods"), variable=self.mods_var, command=self._mods_toggled).pack(side="left")
        self.mods_btn = ttk.Button(mods_row, text=t("opt_mods_choose"), command=self._choose_mods, state="disabled")
        self.mods_btn.pack(side="left", padx=px(8))
        self.mods_count = ttk.Label(mods_row, text="")
        self.mods_count.pack(side="left")
        self.mem_var = tk.BooleanVar(value=True)
        self.jvm_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text=t("opt_memory"), variable=self.mem_var).grid(row=row + 1, column=0, sticky="w", padx=px(10), pady=px(2))
        ttk.Checkbutton(opt, text=t("opt_jvm_args"), variable=self.jvm_var).grid(row=row + 1, column=1, sticky="w", padx=px(10), pady=px(2))

        ttk.Label(self, text=t("backup_notice"), style="Muted.TLabel", wraplength=px(820), justify="left").pack(fill="x", padx=px(6), pady=px(6))

    # ------------------------------------------------------------------ sources
    def reload_instances(self) -> None:
        mine = [Source(f"{i.name}  [GTNH Launcher]", i.path, i.version, i.variant) for i in instances.list_instances()]
        theirs = [
            Source(f"{'★ ' if ext.is_gtnh else ''}{ext.name}  [{ext.source}]", ext.path, ext.version, detect_variant(ext.path))
            for ext in find_external_instances()
        ]
        known = {s.path for s in mine + theirs}
        extra = [s for s in self.browsed if s.path.is_dir() and s.path not in known]
        self.sources = mine + theirs + extra
        self._refresh_combo()

    def _refresh_combo(self, select: Optional[Path] = None) -> None:
        self.inst_combo["values"] = [s.label for s in self.sources]
        if not self.sources:
            self.inst_combo.set("")
            return
        index = next((n for n, s in enumerate(self.sources) if s.path == select), 0) if select else 0
        self.inst_combo.current(index)
        self._instance_changed()

    def _browse_source(self) -> None:
        chosen = filedialog.askdirectory(parent=self, title=t("update_instance"))
        if not chosen:
            return
        path = Path(chosen)
        if not minecraft_dir(path).is_dir():
            messagebox.showerror(t("error"), t("src_not_instance"), parent=self)
            return
        source = Source(f"{path.name}  [{path}]", path, find_version_in_text(path.name), detect_variant(path))
        self.browsed = [s for s in self.browsed if s.path != path] + [source]
        self.sources = [s for s in self.sources if s.path != path] + [source]
        self._refresh_combo(select=path)

    def selected_source(self) -> Optional[Source]:
        i = self.inst_combo.current()
        return self.sources[i] if 0 <= i < len(self.sources) else None

    def _instance_changed(self) -> None:
        src = self.selected_source()
        if not src:
            return
        self.detected.config(text=t("detected_version", v=src.version or t("unknown")))
        self.variant.set(src.variant)
        present = {i.id for i in present_items(minecraft_dir(src.path), OPTIONAL_ITEMS)}
        for item_id, cb in self.opt_checks.items():
            cb.config(state="normal" if item_id in present else "disabled")
            if item_id not in present:
                self.opt_vars[item_id].set(False)
        self.extra_mods, self.selected_mods = [], []
        self.mods_var.set(False)
        self._mods_toggled()
        self._target_changed()

    # ------------------------------------------------------------------ target
    def _filters_changed(self) -> None:
        self.app.settings.update(show_beta=self.show_beta.get(), show_daily=self.show_daily.get())
        if self.show_daily.get() and not self.app.dailies and self.app.daily_error:
            messagebox.showwarning(t("warning"), t("daily_unavailable", err=self.app.daily_error), parent=self)
        self.fill_versions()

    def fill_versions(self) -> None:
        self._targets = self.app.visible_versions(self.show_beta.get(), self.show_daily.get())
        self.target_combo["values"] = [f"{v.id}  ({v.release_date})" for v in self._targets]
        if not self._targets:
            self.target_combo.set("")
            return
        self.target_combo.current(next((i for i, v in enumerate(self._targets) if v.is_stable), 0))  # newest stable
        self._target_changed()

    def target(self) -> Optional[GtnhVersion]:
        i = self.target_combo.current()
        return self._targets[i] if 0 <= i < len(self._targets) else None

    def _target_changed(self) -> None:
        v, src = self.target(), self.selected_source()
        if not v:
            return
        if self.variant.get() == "modern" and not v.modern_url:
            self.variant.set("java8")
        if not self._name_edited:
            self.name.set(default_instance_name(v, self.variant.get()))
        skip = bool(src and upgrade_skips_major(src.version, v.id))
        self.warn.config(text=t("daily_warning") if v.is_daily else t("skip_major_warning") if skip else "")

    # ------------------------------------------------------------------ extra mods
    def _mods_toggled(self) -> None:
        on = self.mods_var.get()
        self.mods_btn.config(state="normal" if on else "disabled")
        if on and not self.extra_mods:
            self._scan_mods()
        self.mods_count.config(text=f"({len(self.selected_mods)})" if on else "")

    def _scan_mods(self) -> None:
        src, v = self.selected_source(), self.target()
        if not src or not v:
            return
        variant, known_versions = self.variant.get(), self.app.versions + self.app.dailies
        self.mods_count.config(text="…")
        self.mods_btn.config(state="disabled")

        def done(result, error):
            self.mods_btn.config(state="normal")
            if error or not self.mods_var.get():
                self.mods_count.config(text="")
                return
            self.extra_mods, self.stock_known = result  # type: ignore[misc]
            self.selected_mods = list(self.extra_mods) if self.stock_known else []
            self.mods_count.config(text=f"({len(self.selected_mods)})")
            self._choose_mods()

        self.app.run_bg(lambda: detect_user_mods(src.path, known_versions, src.version, v, variant, src.variant), done)

    def _choose_mods(self) -> None:
        if not self.extra_mods:
            messagebox.showinfo(t("mods_dialog_title"), t("mods_none"), parent=self)
            return
        px = self.app.px
        dlg = tk.Toplevel(self.app.root)
        dlg.title(t("mods_dialog_title"))
        dlg.configure(bg=theme.BG)
        theme.center_on(dlg, self.app.root, px(620), px(480))
        dlg.transient(self.app.root)
        theme.dark_titlebar(dlg)
        ttk.Label(dlg, text=t("mods_hint") if self.stock_known else t("mods_hint_all"), wraplength=px(580), justify="left").pack(
            fill="x", padx=px(14), pady=px(10)
        )
        box = ttk.Frame(dlg)
        box.pack(fill="both", expand=True, padx=px(14))
        lb = tk.Listbox(box, selectmode="extended", exportselection=False)
        sb = ttk.Scrollbar(box, command=lb.yview)
        lb.config(yscrollcommand=sb.set)
        for i, m in enumerate(self.extra_mods):
            lb.insert("end", m)
            if m in self.selected_mods:
                lb.selection_set(i)
        sb.pack(side="right", fill="y")
        lb.pack(fill="both", expand=True)

        def ok() -> None:
            self.selected_mods = [self.extra_mods[i] for i in lb.curselection()]
            self.mods_count.config(text=f"({len(self.selected_mods)})")
            dlg.destroy()

        ttk.Button(dlg, text=t("ok"), style="Accent.TButton", command=ok).pack(pady=px(12))
        theme.modal(dlg)

    # ------------------------------------------------------------------ go
    def run(self) -> None:
        src, v = self.selected_source(), self.target()
        if not src:
            messagebox.showwarning(t("warning"), t("no_instance"), parent=self)
            return
        if not v:
            messagebox.showwarning(t("warning"), t("no_version"), parent=self)
            return
        if not self.app.confirm_daily(v, self):
            return
        opts = MigrationOptions(
            optional={k for k, var in self.opt_vars.items() if var.get()},
            extra_mods=list(self.selected_mods) if self.mods_var.get() else [],
            copy_memory=self.mem_var.get(),
            copy_jvm_args=self.jvm_var.get(),
        )
        variant = self.variant.get()
        name = self.name.get().strip() or default_instance_name(v, variant)

        def work(reporter: Reporter):
            return update_instance(src.path, v, variant, name, opts, reporter)

        def done(new):
            self.app.set_instance(new)  # type: ignore[arg-type]
            self.reload_instances()
            messagebox.showinfo(t("info"), t("done_update", name=new.name), parent=self)  # type: ignore[attr-defined]
            self.app.show_home()

        self.app.start_task(t("updating_title", v=v.id), work, done)


class VersionsPage(Page):
    title_key = "ver_title"

    def __init__(self, app, scale: float):
        super().__init__(app, scale)
        px = self.px
        bottom = ttk.Frame(self.body)
        bottom.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.action_btn = ttk.Button(bottom, text=t("install_btn"), style="Accent.TButton", command=self._run)
        self.action_btn.pack(side="right")
        self.tabs = TabView(self.body, on_change=self._tab_changed)
        self.tabs.pack(fill="both", expand=True)
        self.install_tab = InstallTab(self.tabs.add(t("tab_install")).body, app)
        self.install_tab.pack(fill="x")
        self.update_tab = UpdateTab(self.tabs.add(t("tab_update")).body, app)
        self.update_tab.pack(fill="x")

    def _tab_changed(self, index: int) -> None:
        self.action_btn.config(text=t("install_btn") if index == 0 else t("update_btn"))

    def _run(self) -> None:
        (self.install_tab if self.tabs.index() == 0 else self.update_tab).run()

    def on_show(self, **kwargs) -> None:
        self.update_tab.reload_instances()
        self.versions_loaded()
        if kwargs.get("tab") == "update":
            self.tabs.select(1)

    def versions_loaded(self) -> None:
        self.install_tab.fill_versions()
        self.update_tab.fill_versions()
