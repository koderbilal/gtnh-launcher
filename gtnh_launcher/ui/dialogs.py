"""Modal dialogs shared by several pages."""

from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from tkinter import ttk
from typing import Callable, Optional

from ..auth import microsoft
from ..auth.accounts import Account
from ..i18n import t
from . import theme


class DeviceCodeDialog(tk.Toplevel):
    """Microsoft sign-in with the device-code flow: shows a short code, then waits until the user has
    entered it in the browser. Nothing is embedded and no secret is involved."""

    def __init__(self, app, client_id: str, on_done: Callable[[Account], None]):
        super().__init__(app.root)
        self.app, self.client_id, self.on_done = app, client_id, on_done
        self.cancel_event = threading.Event()
        self.code: Optional[microsoft.DeviceCode] = None
        px = app.px
        self.title(t("acc_code_title"))
        self.configure(bg=theme.BG)
        self.transient(app.root)
        self.resizable(False, False)
        theme.center_on(self, app.root, px(540), px(340))
        theme.dark_titlebar(self)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        ttk.Label(self, text=t("acc_code_help"), wraplength=px(490)).pack(anchor="w", padx=px(26), pady=(px(24), px(4)))
        self.url = tk.Label(self, text="…", bg=theme.BG, fg="#6cb4ff", cursor="hand2", font=("TkDefaultFont", -px(16), "underline"))
        self.url.pack(anchor="w", padx=px(26))
        self.url.bind("<Button-1>", lambda _e: self.open_browser())
        self.code_label = tk.Label(
            self, text="…", bg=theme.PANEL, fg="#ffffff", font=("TkFixedFont", -px(36), "bold"), padx=px(22), pady=px(10)
        )
        self.code_label.pack(pady=px(18))
        self.status = ttk.Label(self, text=t("acc_code_waiting"), style="Muted.TLabel", wraplength=px(490), justify="left")
        self.status.pack(padx=px(26), anchor="w")
        row = ttk.Frame(self)
        row.pack(pady=px(20))
        self.copy_btn = ttk.Button(row, text=t("acc_copy_code"), command=self.copy_code, state="disabled")
        self.copy_btn.pack(side="left", padx=px(5))
        self.open_btn = ttk.Button(row, text=t("acc_open_browser"), command=self.open_browser, state="disabled")
        self.open_btn.pack(side="left", padx=px(5))
        ttk.Button(row, text=t("cancel"), command=self.cancel).pack(side="left", padx=px(5))
        theme.modal(self)
        app.run_bg(lambda: microsoft.start_device_flow(client_id), self._got_code)

    def _alive(self) -> bool:
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def _got_code(self, code, error) -> None:
        if not self._alive():
            return
        if error is not None:
            self.status.config(text=str(error), style="Warn.TLabel")
            return
        self.code = code
        self.url.config(text=code.verification_uri)
        self.code_label.config(text=code.user_code)
        self.copy_btn.config(state="normal")
        self.open_btn.config(state="normal")
        self.open_browser()

        def work():
            tokens = microsoft.poll_device_flow(self.client_id, code, self.cancel_event)
            login = microsoft.minecraft_login(tokens.access_token)
            return login, tokens

        self.app.run_bg(work, self._finished)

    def _finished(self, result, error) -> None:
        if not self._alive():
            return
        if error is not None:
            self.status.config(text=str(error), style="Warn.TLabel")
            return
        login, tokens = result
        account = self.app.accounts.add_microsoft(login, tokens, self.client_id)
        self.destroy()
        self.on_done(account)

    def open_browser(self) -> None:
        if self.code:
            webbrowser.open(self.code.verification_uri)

    def copy_code(self) -> None:
        if self.code:
            self.clipboard_clear()
            self.clipboard_append(self.code.user_code)
            self.status.config(text=t("copied"), style="Ok.TLabel")

    def cancel(self) -> None:
        self.cancel_event.set()
        if self._alive():
            self.destroy()
