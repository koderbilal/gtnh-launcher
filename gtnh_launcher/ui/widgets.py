"""Reusable widgets: canvas buttons, tooltip, task bar, scrollable page, tab strip."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from PIL import ImageTk

from ..i18n import t
from . import render, theme


class Tooltip:
    """Small text bubble shown next to the pointer while it rests on a widget or canvas tag."""

    def __init__(self, master: tk.Misc, delay: int = 450):
        self.master = master
        self.delay = delay
        self._job: Optional[str] = None
        self._tip: Optional[tk.Toplevel] = None

    def show_later(self, text: str, x: int, y: int) -> None:
        self.hide()
        self._job = self.master.after(self.delay, lambda: self._show(text, x, y))

    def _show(self, text: str, x: int, y: int) -> None:
        self._tip = tip = tk.Toplevel(self.master)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{x + 14}+{y + 18}")
        tk.Label(tip, text=text, bg="#1b2742", fg=theme.FG, padx=9, pady=4, bd=1, relief="solid", highlightthickness=0).pack()

    def hide(self) -> None:
        if self._job:
            self.master.after_cancel(self._job)
            self._job = None
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


class CanvasButton:
    """Flat rounded button drawn on a Canvas (so it can sit on the artwork) with hover/pressed/disabled looks."""

    def __init__(
        self,
        canvas: tk.Canvas,
        x: int,
        y: int,
        w: int,
        h: int,
        text: str,
        command: Callable[[], None],
        *,
        fill: str,
        hover: str,
        down: str,
        font: tuple,
        icon: Optional[object] = None,
        fg: str = "#ffffff",
        radius: float = 4,
        disabled_fill: str = "#2a3347",
    ):
        self.canvas, self.command = canvas, command
        self.enabled = True
        self._inside = False
        self._tag = f"btn{id(self)}"
        hexrgb = lambda c: tuple(int(c[i : i + 2], 16) for i in (1, 3, 5))  # noqa: E731
        self._imgs = {
            name: ImageTk.PhotoImage(render.button_image((w, h), hexrgb(color), radius))
            for name, color in (("normal", fill), ("hover", hover), ("down", down), ("off", disabled_fill))
        }
        self._bg = canvas.create_image(x, y, image=self._imgs["normal"], anchor="nw", tags=(self._tag,))
        self._icon_img = icon
        gap = 8
        if icon is not None:
            self._icon = canvas.create_image(0, y + h // 2, image=icon, anchor="w", tags=(self._tag,))
        else:
            self._icon = None
        self._text = canvas.create_text(0, y + h // 2, text=text, fill=fg, font=font, anchor="w", tags=(self._tag,))
        self._fg = fg
        self._box = (x, y, w, h)
        self._gap = gap
        self._layout()
        for seq, handler in (
            ("<Enter>", self._enter),
            ("<Leave>", self._leave),
            ("<ButtonPress-1>", self._press),
            ("<ButtonRelease-1>", self._release),
        ):
            canvas.tag_bind(self._tag, seq, handler)

    def _layout(self) -> None:
        x, y, w, h = self._box
        text_w = self._text_width()
        icon_w = self._icon_img.width() if self._icon_img is not None else 0  # type: ignore[attr-defined]
        total = text_w + (icon_w + self._gap if icon_w else 0)
        start = x + (w - total) // 2
        if self._icon is not None:
            self.canvas.coords(self._icon, start, y + h // 2)
            start += icon_w + self._gap
        self.canvas.coords(self._text, start, y + h // 2)

    def _text_width(self) -> int:
        bbox = self.canvas.bbox(self._text)
        return (bbox[2] - bbox[0]) if bbox else 0

    def _show(self, state: str) -> None:
        self.canvas.itemconfigure(self._bg, image=self._imgs[state])

    def _enter(self, _e=None) -> None:
        self._inside = True
        if self.enabled:
            self._show("hover")
            self.canvas.configure(cursor="hand2")

    def _leave(self, _e=None) -> None:
        self._inside = False
        self._show("normal" if self.enabled else "off")
        self.canvas.configure(cursor="")

    def _press(self, _e=None) -> None:
        if self.enabled:
            self._show("down")

    def _release(self, _e=None) -> None:
        if not self.enabled:
            return
        self._show("hover" if self._inside else "normal")
        if self._inside:
            self.command()

    def set_text(self, text: str) -> None:
        self.canvas.itemconfigure(self._text, text=text)
        self._layout()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self._show("normal" if enabled else "off")
        self.canvas.itemconfigure(self._text, fill=self._fg if enabled else theme.DISABLED)
        if not enabled:
            self.canvas.configure(cursor="")

    def set_visible(self, visible: bool) -> None:
        state = "normal" if visible else "hidden"
        for item in (self._bg, self._icon, self._text):
            if item is not None:
                self.canvas.itemconfigure(item, state=state)


class TaskBar(tk.Frame):
    """Floating progress strip shown while something is being downloaded, installed or prepared."""

    def __init__(self, master: tk.Misc, on_cancel: Callable[[], None], scale: float = 1.0):
        super().__init__(master, bg="#0d1526", highlightthickness=1, highlightbackground=theme.BORDER)
        px = lambda n: max(1, round(n * scale))  # noqa: E731
        self.title = tk.Label(self, text="", bg="#0d1526", fg=theme.FG, anchor="w", font=("TkDefaultFont", -round(14 * scale), "bold"))
        self.title.grid(row=0, column=0, sticky="w", padx=px(14), pady=(px(10), 0))
        self.bar = ttk.Progressbar(self, mode="determinate", maximum=1000, style="Horizontal.TProgressbar")
        self.bar.grid(row=1, column=0, sticky="ew", padx=px(14), pady=px(6))
        self.detail = tk.Label(self, text="", bg="#0d1526", fg=theme.MUTED, anchor="w")
        self.detail.grid(row=2, column=0, sticky="w", padx=px(14), pady=(0, px(10)))
        self.cancel = ttk.Button(self, text=t("cancel"), command=on_cancel)
        self.cancel.grid(row=0, column=1, rowspan=3, padx=px(14))
        self.columnconfigure(0, weight=1)

    def start(self, title: str) -> None:
        self.title.config(text=title)
        self.detail.config(text="")
        self.bar.config(mode="determinate", value=0)
        self.cancel.state(["!disabled"])

    def update_progress(self, label: str, fraction: Optional[float]) -> None:
        self.detail.config(text=label)
        if fraction is None:
            if str(self.bar.cget("mode")) != "indeterminate":
                self.bar.config(mode="indeterminate")
            self.bar.step(12)
        else:
            if str(self.bar.cget("mode")) != "determinate":
                self.bar.config(mode="determinate")
            self.bar.config(value=int(max(0.0, min(1.0, fraction)) * 1000))


class ScrollPage(ttk.Frame):
    """Vertically scrollable page; the scrollbar only appears when the content does not fit."""

    def __init__(self, parent: tk.Misc):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=theme.BG, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self._sync())
        self.canvas.bind("<Configure>", lambda e: self._sync())
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(seq, self._wheel, add="+")

    def _sync(self) -> None:
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.itemconfigure(self._win, width=width)
        need = self.body.winfo_reqheight()
        self.canvas.configure(scrollregion=(0, 0, width, max(need, height)))
        if need > height + 1:
            if not self.bar.winfo_ismapped():
                self.bar.pack(side="right", fill="y")
        else:
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def _wheel(self, event: tk.Event) -> None:
        try:
            if not self.winfo_ismapped() or not self.bar.winfo_ismapped():
                return
            if event.widget.winfo_toplevel() is not self.winfo_toplevel():
                return
            widget_class = event.widget.winfo_class()
        except tk.TclError:  # this page was destroyed (language change) but the global binding lives on
            return
        if widget_class in ("Treeview", "Listbox", "Text"):
            return
        if event.num == 4:
            step = -1
        elif event.num == 5:
            step = 1
        else:
            step = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(step * 3, "units")


class TabView(ttk.Frame):
    """Tab strip with equal-size tabs, a lighter selected tab and an accent line on top of it."""

    def __init__(self, parent: tk.Misc, on_change: Optional[Callable[[int], None]] = None):
        super().__init__(parent)
        self._on_change = on_change
        self._tabs: list[tuple[tk.Frame, tk.Frame, tk.Label, ScrollPage]] = []
        self._current = -1
        self.strip = ttk.Frame(self)
        self.strip.pack(fill="x")
        self.content = tk.Frame(self, bg=theme.BG, highlightthickness=1, highlightbackground=theme.BORDER, bd=0)
        self.content.pack(fill="both", expand=True)

    def add(self, text: str) -> ScrollPage:
        i = len(self._tabs)
        cell = tk.Frame(self.strip, bg=theme.PANEL, cursor="hand2")
        cell.grid(row=0, column=i, sticky="ew", padx=(0, 3))
        self.strip.columnconfigure(i, uniform="tabs", minsize=150)
        line = tk.Frame(cell, bg=theme.PANEL, height=3)
        line.pack(fill="x")
        label = tk.Label(cell, text=text, bg=theme.PANEL, fg=theme.MUTED, padx=24, pady=9, font=("TkDefaultFont", -14, "bold"), cursor="hand2")
        label.pack(fill="x")
        page = ScrollPage(self.content)
        self._tabs.append((cell, line, label, page))
        for w in (cell, line, label):
            w.bind("<Button-1>", lambda e, n=i: self.select(n))
        if i == 0:
            self.select(0)
        return page

    def select(self, index: int) -> None:
        if index == self._current:
            return
        for n, (cell, line, label, page) in enumerate(self._tabs):
            active = n == index
            bg = "#1d2a47" if active else theme.PANEL
            cell.config(bg=bg)
            label.config(bg=bg, fg=theme.FG if active else theme.MUTED)
            line.config(bg=theme.ACCENT if active else bg)
            if active:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        self._current = index
        if self._on_change:
            self._on_change(index)

    def index(self) -> int:
        return max(self._current, 0)


class Page(tk.Frame):
    """A page shown to the right of the sidebar: the wallpaper (blurred and dimmed) as backdrop and a card
    holding a header (back button + title) and the page body."""

    title_key = ""

    def __init__(self, app, scale: float):
        super().__init__(app.root, bg=theme.BG)
        self.app = app
        self.scale = scale
        px = self.px = app.px
        width, height = app.W - app.sidebar_w, app.H
        self._backdrop = ImageTk.PhotoImage(app.page_backdrop())
        tk.Label(self, image=self._backdrop, bd=0, highlightthickness=0).place(x=0, y=0, relwidth=1, relheight=1)
        self.card = tk.Frame(self, bg=theme.BG, highlightthickness=1, highlightbackground=theme.BORDER)
        self.card.place(x=px(28), y=px(22), width=width - 2 * px(28), height=height - 2 * px(22))
        head = tk.Frame(self.card, bg=theme.BG)
        head.pack(fill="x", padx=px(22), pady=(px(16), px(6)))
        self.back_btn = ttk.Button(head, text=t("back"), command=app.show_home)
        self.back_btn.pack(side="left")
        ttk.Label(head, text=t(self.title_key) if self.title_key else "", style="Title.TLabel").pack(side="left", padx=px(16))
        self.head_right = tk.Frame(head, bg=theme.BG)
        self.head_right.pack(side="right")
        ttk.Separator(self.card).pack(fill="x", padx=px(22))
        self.body = tk.Frame(self.card, bg=theme.BG)
        self.body.pack(fill="both", expand=True, padx=px(22), pady=(px(10), px(14)))

    def on_show(self, **kwargs) -> None:
        """Called every time the page becomes visible."""

    def on_hide(self) -> None:
        """Called when the user leaves the page."""
