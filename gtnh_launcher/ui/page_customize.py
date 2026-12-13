"""Customize page: per-instance memory, Java, JVM arguments and window settings."""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from .. import instances, javas, launcher, sysinfo
from ..instances import Instance
from ..sysinfo import default_memory_max_mb, total_ram_mb
from ..util import Reporter, read_json
from .java_dialogs import DetectDialog, DownloadDialog
from .widgets import Page, ScrollPage
from ..i18n import t


class CustomizePage(Page):
    title_key = "cust_title"

    def __init__(self, app, scale: float):
        super().__init__(app, scale)
        px = self.px
        self.inst: Optional[Instance] = None
        self.instances: list[Instance] = []
        self._flash_job: Optional[str] = None

        self.v_max = tk.StringVar()
        self.v_min = tk.StringVar()
        self.v_java_mode = tk.StringVar(value="auto")
        self.v_java = tk.StringVar()
        self.v_jvm = tk.StringVar()
        self.v_width = tk.StringVar(value="0")
        self.v_height = tk.StringVar(value="0")
        self.v_full = tk.BooleanVar(value=False)

        scroll = ScrollPage(self.body)
        scroll.pack(fill="both", expand=True)
        root = scroll.body

        top = ttk.Frame(root)
        top.pack(fill="x", pady=(0, px(8)))
        ttk.Label(top, text=t("cust_instance")).pack(side="left")
        self.inst_combo = ttk.Combobox(top, state="readonly", width=36)
        self.inst_combo.pack(side="left", padx=px(8))
        self.inst_combo.bind("<<ComboboxSelected>>", lambda _e: self._combo_changed())
        ttk.Button(top, text=t("cust_versions"), command=lambda: app.show_page("versions")).pack(side="left")
        self.folder_btn = ttk.Button(top, text=t("open_folder"), command=self.open_game_folder)
        self.folder_btn.pack(side="left", padx=px(6))
        self.delete_btn = ttk.Button(top, text=t("cust_delete"), style="Danger.TButton", command=self.delete)
        self.delete_btn.pack(side="left")

        self.empty = ttk.Frame(root)
        ttk.Label(self.empty, text=t("home_not_installed"), style="Muted.TLabel").pack(anchor="w", pady=px(10))
        ttk.Button(self.empty, text=t("cust_install_first"), style="Accent.TButton", command=lambda: app.show_page("versions")).pack(
            anchor="w"
        )

        self.form = ttk.Frame(root)
        self._build_memory(px)
        self._build_java(px)
        self._build_jvm(px)
        self._build_window(px)

        actions = ttk.Frame(self.form)
        actions.pack(fill="x", pady=(px(14), px(4)))
        ttk.Button(actions, text=t("save"), style="Accent.TButton", command=self.save).pack(side="left")
        ttk.Button(actions, text=t("cust_reset"), command=self.reset).pack(side="left", padx=px(8))
        self.flash_label = ttk.Label(actions, text="", style="Ok.TLabel")
        self.flash_label.pack(side="left", padx=px(10))

    # ------------------------------------------------------------------ sections
    def _section(self, title: str) -> ttk.LabelFrame:
        box = ttk.LabelFrame(self.form, text=title)
        box.pack(fill="x", pady=(0, self.px(10)))
        return box

    def _build_memory(self, px) -> None:
        box = self._section(t("cust_memory"))
        total = total_ram_mb() or 32768
        cap = max(2048, total)
        grid = ttk.Frame(box)
        grid.pack(fill="x", padx=px(12), pady=px(10))
        ttk.Label(grid, text=t("cust_mem_max")).grid(row=0, column=0, sticky="w")
        ttk.Spinbox(grid, from_=512, to=cap, increment=256, textvariable=self.v_max, width=8).grid(row=0, column=1, padx=px(8))
        ttk.Label(grid, text="MB").grid(row=0, column=2, sticky="w")
        ttk.Label(grid, text=t("cust_mem_min")).grid(row=0, column=3, sticky="w", padx=(px(26), 0))
        ttk.Spinbox(grid, from_=256, to=cap, increment=256, textvariable=self.v_min, width=8).grid(row=0, column=4, padx=px(8))
        ttk.Label(grid, text="MB").grid(row=0, column=5, sticky="w")
        ram = f"{total_ram_mb() / 1024:.1f} GB" if total_ram_mb() else t("unknown")
        ttk.Label(box, text=t("cust_mem_hint", ram=ram), style="Muted.TLabel", wraplength=px(760), justify="left").pack(
            anchor="w", padx=px(12), pady=(0, px(10))
        )

    def _build_java(self, px) -> None:
        box = self._section("Java")
        self.rb_auto = ttk.Radiobutton(box, text="", value="auto", variable=self.v_java_mode, command=self._java_mode_changed)
        self.rb_auto.pack(anchor="w", padx=px(12), pady=(px(10), 0))
        ttk.Radiobutton(box, text=t("cust_java_custom"), value="custom", variable=self.v_java_mode, command=self._java_mode_changed).pack(
            anchor="w", padx=px(12), pady=(px(4), 0)
        )
        row = ttk.Frame(box)
        row.pack(fill="x", padx=px(12), pady=(px(6), px(10)))
        self.java_entry = ttk.Entry(row, textvariable=self.v_java)
        self.java_entry.pack(side="left", fill="x", expand=True)
        self.java_buttons = [
            ttk.Button(row, text=t("java_detect"), command=self.detect_java),
            ttk.Button(row, text=t("browse"), command=self.browse_java),
            ttk.Button(row, text=t("java_download"), command=self.download_java),
            ttk.Button(row, text=t("java_test"), command=self.test_java),
        ]
        for b in self.java_buttons:
            b.pack(side="left", padx=(px(6), 0))

    def _build_jvm(self, px) -> None:
        box = self._section(t("cust_jvm"))
        ttk.Entry(box, textvariable=self.v_jvm).pack(fill="x", padx=px(12), pady=(px(10), px(4)))
        ttk.Label(box, text=t("cust_jvm_hint"), style="Muted.TLabel", wraplength=px(760), justify="left").pack(
            anchor="w", padx=px(12), pady=(0, px(10))
        )

    def _build_window(self, px) -> None:
        box = self._section(t("cust_window"))
        row = ttk.Frame(box)
        row.pack(fill="x", padx=px(12), pady=px(10))
        ttk.Label(row, text=t("cust_width")).pack(side="left")
        ttk.Spinbox(row, from_=0, to=10000, increment=10, textvariable=self.v_width, width=7).pack(side="left", padx=px(8))
        ttk.Label(row, text=t("cust_height")).pack(side="left", padx=(px(14), 0))
        ttk.Spinbox(row, from_=0, to=10000, increment=10, textvariable=self.v_height, width=7).pack(side="left", padx=px(8))
        ttk.Checkbutton(row, text=t("cust_fullscreen"), variable=self.v_full).pack(side="left", padx=px(20))
        ttk.Label(box, text=t("cust_window_hint"), style="Muted.TLabel", wraplength=px(760), justify="left").pack(
            anchor="w", padx=px(12), pady=(0, px(10))
        )

    # ------------------------------------------------------------------ loading
    def on_show(self, **kwargs) -> None:
        self.reload()

    def reload(self) -> None:
        self.instances = instances.list_instances()
        self.inst_combo["values"] = [i.name if i.name == i.id else f"{i.name}  [{i.id}]" for i in self.instances]
        current = self.app.current_instance()
        if current and any(i.id == current.id for i in self.instances):
            self.inst_combo.current(next(n for n, i in enumerate(self.instances) if i.id == current.id))
            self._load(current)
        else:
            self.inst_combo.set("")
            self._load(None)

    def _combo_changed(self) -> None:
        index = self.inst_combo.current()
        if 0 <= index < len(self.instances):
            self.app.set_instance(self.instances[index])
            self._load(self.instances[index])

    def _load(self, inst: Optional[Instance]) -> None:
        self.inst = inst
        has = inst is not None
        for widget in (self.folder_btn, self.delete_btn):
            widget.config(state="normal" if has else "disabled")
        if not has:
            self.form.pack_forget()
            self.empty.pack(fill="x")
            return
        self.empty.pack_forget()
        self.form.pack(fill="x")
        s = inst.settings
        self.v_max.set(str(inst.memory_max))
        self.v_min.set(str(inst.memory_min))
        custom = str(s.get("java_path") or "")
        self.v_java_mode.set("custom" if custom else "auto")
        self.v_java.set(custom)
        self.v_jvm.set(str(s.get("jvm_args") or ""))
        self.v_width.set(str(int(s.get("width") or 0)))
        self.v_height.set(str(int(s.get("height") or 0)))
        self.v_full.set(bool(s.get("fullscreen")))
        self.rb_auto.config(text=t("cust_java_auto", major=self._auto_major()))
        self._java_mode_changed()

    # ------------------------------------------------------------------ Java
    def _declared_majors(self) -> list[int]:
        """Java versions the pack says it supports (read from the local component file only: no network)."""
        if not self.inst:
            return []
        data = read_json(self.inst.path / "patches" / "net.minecraft.json", {}) or {}
        return sorted({int(m) for m in data.get("compatibleJavaMajors", []) if str(m).isdigit()}, reverse=True)

    def _auto_major(self) -> int:
        majors = self._declared_majors()
        if majors:
            return launcher.default_java_major(majors)
        return 8 if self.inst and self.inst.variant == "java8" else launcher.DEFAULT_JAVA_MAJOR

    def _java_mode_changed(self) -> None:
        state = "normal" if self.v_java_mode.get() == "custom" else "disabled"
        self.java_entry.config(state=state)
        for button in self.java_buttons:
            button.config(state=state)

    def _set_java(self, path: Path) -> None:
        self.v_java.set(str(path))
        self.v_java_mode.set("custom")
        self._java_mode_changed()

    def detect_java(self) -> None:
        from .. import paths

        def done(found, error):
            if error or not found:
                messagebox.showinfo(t("info"), t("java_detect_none"), parent=self)
            else:
                DetectDialog(self.app, found, self._set_java)

        self.app.run_bg(lambda: javas.detect_system_javas(paths.java_dir()), done)

    def browse_java(self) -> None:
        kinds = [("java", "java.exe javaw.exe"), ("*", "*.*")] if sys.platform.startswith("win") else []
        chosen = filedialog.askopenfilename(parent=self, title=t("java_exe"), filetypes=kinds)
        if chosen:
            self._set_java(Path(chosen))

    def download_java(self) -> None:
        wanted = self._declared_majors() or ([8] if self.inst and self.inst.variant == "java8" else [25, 21, 17])
        DownloadDialog(self.app, wanted, self._set_java)

    def test_java(self) -> None:
        path = self.v_java.get().strip()
        if not path:
            return

        def done(result, error):
            major, line = result if result else (None, str(error))
            if major is None:
                messagebox.showerror(t("error"), t("java_test_fail", line=line), parent=self)
            else:
                messagebox.showinfo(t("info"), t("java_test_ok", major=major, line=line), parent=self)

        self.app.run_bg(lambda: javas.probe_java(Path(path)), done)

    # ------------------------------------------------------------------ actions
    def save(self) -> None:
        inst = self.inst
        if inst is None:
            return
        try:
            mem_max, mem_min = int(self.v_max.get()), int(self.v_min.get())
            width, height = int(self.v_width.get() or 0), int(self.v_height.get() or 0)
        except ValueError:
            messagebox.showerror(t("error"), t("cust_bad_number"), parent=self)
            return
        if mem_min > mem_max:
            messagebox.showerror(t("error"), t("cust_min_gt_max"), parent=self)
            return
        java = self.v_java.get().strip() if self.v_java_mode.get() == "custom" else ""
        if self.v_java_mode.get() == "custom" and not Path(java).is_file():
            messagebox.showerror(t("error"), t("cust_java_missing"), parent=self)
            return
        inst.save_settings(
            memory_min=mem_min,
            memory_max=mem_max,
            java_path=java,
            jvm_args=self.v_jvm.get().strip(),
            width=max(0, width),
            height=max(0, height),
            fullscreen=self.v_full.get(),
        )
        self.app.home.update_state()
        self._flash(t("saved"))

    def reset(self) -> None:
        if self.inst is None:
            return
        self.v_max.set(str(default_memory_max_mb()))
        self.v_min.set("1024")
        self.v_java_mode.set("auto")
        self.v_java.set("")
        self.v_jvm.set("")
        self.v_width.set("0")
        self.v_height.set("0")
        self.v_full.set(False)
        self._java_mode_changed()
        self.save()

    def _flash(self, text: str) -> None:
        self.flash_label.config(text=text)
        if self._flash_job:
            self.after_cancel(self._flash_job)
        self._flash_job = self.after(3000, lambda: self.flash_label.config(text=""))

    def open_game_folder(self) -> None:
        if self.inst:
            sysinfo.open_folder(self.inst.game_dir)

    def delete(self) -> None:
        inst = self.inst
        if inst is None or not messagebox.askyesno(t("warning"), t("cust_delete_confirm", name=inst.name), parent=self):
            return

        def work(reporter: Reporter):
            reporter.progress(t("cust_deleting", name=inst.name), None)
            instances.delete_instance(inst)

        def done(_result):
            if self.app.settings.get("current_instance") == inst.id:
                self.app.settings.set("current_instance", "")
            self.app.home.update_state()
            self.reload()

        self.app.start_task(t("cust_deleting", name=inst.name), work, done)
