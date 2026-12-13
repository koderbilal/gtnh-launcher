"""Account page: list of accounts, Microsoft sign-in, offline accounts."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

from ..auth.accounts import Account
from ..auth.microsoft import AuthError
from ..i18n import t
from .dialogs import DeviceCodeDialog
from .widgets import Page


class AccountPage(Page):
    title_key = "acc_title"

    def __init__(self, app, scale: float):
        super().__init__(app, scale)
        px = self.px

        left = ttk.Frame(self.body)
        left.pack(side="left", fill="both", expand=True)
        ttk.Label(left, text=t("acc_list"), style="Heading.TLabel").pack(anchor="w", pady=(0, px(6)))
        box = ttk.Frame(left)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("active", "name", "type"), show="headings", selectmode="browse")
        for col, key, width, anchor in (
            ("active", "", 44, "center"),
            ("name", "acc_col_name", 240, "w"),
            ("type", "acc_col_type", 130, "w"),
        ):
            self.tree.heading(col, text=t(key) if key else "", anchor="w")
            self.tree.column(col, width=px(width), anchor=anchor, stretch=(col == "name"))
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self.use_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._selection_changed())
        self.empty = ttk.Label(left, text=t("acc_none"), style="Muted.TLabel")

        row = ttk.Frame(left)
        row.pack(fill="x", pady=(px(10), 0))
        self.use_btn = ttk.Button(row, text=t("acc_use"), style="Accent.TButton", command=self.use_selected)
        self.use_btn.pack(side="left")
        self.remove_btn = ttk.Button(row, text=t("acc_remove"), style="Danger.TButton", command=self.remove_selected)
        self.remove_btn.pack(side="left", padx=px(8))

        right = ttk.Frame(self.body)
        right.pack(side="right", fill="y", padx=(px(30), 0))
        wrap = px(350)
        ttk.Label(right, text=t("acc_ms_title"), style="Heading.TLabel").pack(anchor="w")
        ttk.Label(right, text=t("acc_ms_hint"), style="Muted.TLabel", wraplength=wrap, justify="left").pack(
            anchor="w", pady=(px(4), px(10))
        )
        self.ms_btn = ttk.Button(right, text=t("acc_ms_login"), style="Accent.TButton", command=self.microsoft_login)
        self.ms_btn.pack(anchor="w")
        self.ms_warn = ttk.Label(right, text=t("acc_no_client_id"), style="Warn.TLabel", wraplength=wrap, justify="left")
        ttk.Separator(right).pack(fill="x", pady=px(22))

        ttk.Label(right, text=t("acc_offline"), style="Heading.TLabel").pack(anchor="w")
        ttk.Label(right, text=t("acc_offline_hint"), style="Muted.TLabel", wraplength=wrap, justify="left").pack(
            anchor="w", pady=(px(4), px(10))
        )
        entry_row = ttk.Frame(right)
        entry_row.pack(fill="x")
        ttk.Label(entry_row, text=t("acc_offline_name")).pack(side="left")
        self.name_var = tk.StringVar()
        entry = ttk.Entry(entry_row, textvariable=self.name_var, width=18)
        entry.pack(side="left", padx=px(8), fill="x", expand=True)
        entry.bind("<Return>", lambda _e: self.add_offline())
        ttk.Button(right, text=t("acc_offline_add"), command=self.add_offline).pack(anchor="w", pady=(px(10), 0))

    # ------------------------------------------------------------------ state
    def on_show(self, **kwargs) -> None:
        self.reload()
        if self.app.client_id():
            self.ms_warn.pack_forget()
        else:
            self.ms_warn.pack(anchor="w", pady=(self.px(10), 0), after=self.ms_btn)

    def reload(self) -> None:
        current = self.app.current_account()
        self.tree.delete(*self.tree.get_children())
        for acc in self.app.accounts.accounts:
            kind = t("acc_type_msa") if acc.is_microsoft else t("acc_type_offline")
            self.tree.insert("", "end", iid=acc.id, values=("●" if current and acc.id == current.id else "", acc.name, kind))
        if self.app.accounts.accounts:
            self.empty.pack_forget()
            if current and self.tree.exists(current.id):
                self.tree.selection_set(current.id)
        else:
            self.empty.pack(anchor="w", pady=(self.px(8), 0))
        self._selection_changed()

    def selected(self) -> Optional[Account]:
        sel = self.tree.selection()
        return self.app.accounts.get(sel[0]) if sel else None

    def _selection_changed(self) -> None:
        state = "normal" if self.selected() else "disabled"
        self.use_btn.config(state=state)
        self.remove_btn.config(state=state)

    # ------------------------------------------------------------------ actions
    def use_selected(self) -> None:
        acc = self.selected()
        if acc:
            self.app.set_account(acc)
            self.reload()

    def remove_selected(self) -> None:
        acc = self.selected()
        if not acc or not messagebox.askyesno(t("warning"), t("acc_remove_confirm", name=acc.name), parent=self):
            return
        was_current = self.app.current_account() == acc
        self.app.accounts.remove(acc.id)
        if was_current:
            self.app.settings.set("current_account", "")
        self.app.home.refresh_account()
        self.reload()

    def microsoft_login(self) -> None:
        client_id = self.app.client_id()
        if not client_id:
            messagebox.showinfo(t("acc_title"), t("acc_no_client_id"), parent=self)
            return
        DeviceCodeDialog(self.app, client_id, self._signed_in)

    def _signed_in(self, account: Account) -> None:
        self.app.set_account(account)
        self.reload()
        messagebox.showinfo(t("acc_title"), t("acc_signed_in", name=account.name), parent=self)

    def add_offline(self) -> None:
        try:
            account = self.app.accounts.add_offline(self.name_var.get())
        except AuthError as e:
            messagebox.showerror(t("error"), str(e), parent=self)
            return
        self.name_var.set("")
        self.app.set_account(account)
        self.reload()
