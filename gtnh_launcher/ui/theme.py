"""Dark theme for Tk/ttk (clam based) in the launcher's navy/amber palette."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BG = "#0b1220"
PANEL = "#111a2e"
RAISED = "#1b2742"
FIELD = "#0e1628"
BORDER = "#26334f"
FG = "#e8edf7"
MUTED = "#8b97b3"
DISABLED = "#566079"
ACCENT = "#c96f00"  # the orange "Play" colour
ACCENT_HOVER = "#e58200"
ACCENT_DOWN = "#a85c00"
SECONDARY = "#1f3a56"  # the "Customize" slate blue
SECONDARY_HOVER = "#2a4d73"
SELECT = "#2b4a73"
AMBER = "#ffb000"
DANGER = "#c0392b"
WARN = "#f5a524"
OK = "#46c46f"

_FAMILIES = ("Segoe UI", "Inter", "Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans")
_TITLE_FAMILIES = ("Arial Black", "Segoe UI Black", "Montserrat", "Noto Sans Black", "DejaVu Sans")


def pick_family(root: tk.Misc, candidates: tuple[str, ...] = _FAMILIES) -> str:
    families = set(tkfont.families(root))
    for name in candidates:
        if name in families:
            return name
    return tkfont.nametofont("TkDefaultFont").actual("family")


def title_family(root: tk.Misc) -> str:
    return pick_family(root, _TITLE_FAMILIES)


def dark_titlebar(window: tk.Misc) -> None:
    """Best effort: dark native title bar on Windows 10/11."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new / old id)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:  # noqa: BLE001 - cosmetic only
        pass


def apply_dark(root: tk.Tk, scale: float = 1.0) -> str:
    """Style every widget. `scale` is the UI scale factor (fonts and paddings follow it). Returns the font family."""
    family = pick_family(root)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name).configure(family=family, size=-round(13 * scale))
    tkfont.nametofont("TkFixedFont").configure(size=-round(13 * scale))

    root.configure(bg=BG)
    for pattern, value in (
        ("*Background", BG),
        ("*Foreground", FG),
        ("*activeBackground", RAISED),
        ("*activeForeground", FG),
        ("*selectBackground", SELECT),
        ("*selectForeground", "#ffffff"),
        ("*highlightBackground", BG),
        ("*disabledForeground", DISABLED),
        ("*Listbox.background", FIELD),
        ("*Listbox.foreground", FG),
        ("*Listbox.relief", "flat"),
        ("*Listbox.highlightThickness", 1),
        ("*Listbox.highlightColor", ACCENT),
        ("*Listbox.highlightBackground", BORDER),
        ("*Entry.background", FIELD),
        ("*Entry.foreground", FG),
        ("*Text.background", FIELD),
        ("*Text.foreground", FG),
        ("*TCombobox*Listbox.background", FIELD),
        ("*TCombobox*Listbox.foreground", FG),
        ("*TCombobox*Listbox.selectBackground", SELECT),
        ("*TCombobox*Listbox.selectForeground", "#ffffff"),
        ("*Menu.background", PANEL),
        ("*Menu.foreground", FG),
    ):
        root.option_add(pattern, value)

    px = lambda n: max(1, round(n * scale))  # noqa: E731
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(
        ".",
        background=BG,
        foreground=FG,
        fieldbackground=FIELD,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        troughcolor=FIELD,
        insertcolor=FG,
        selectbackground=SELECT,
        selectforeground="#ffffff",
        focuscolor=BG,
        font=(family, -round(13 * scale)),
    )
    s.map(".", foreground=[("disabled", DISABLED)])

    s.configure("TFrame", background=BG)
    s.configure("Card.TFrame", background=PANEL)
    s.configure("TLabel", background=BG, foreground=FG)
    s.configure("Card.TLabel", background=PANEL, foreground=FG)
    s.configure("Title.TLabel", background=BG, foreground=FG, font=(family, -round(24 * scale), "bold"))
    s.configure("Heading.TLabel", background=BG, foreground=AMBER, font=(family, -round(14 * scale), "bold"))
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Warn.TLabel", foreground=WARN)
    s.configure("Ok.TLabel", foreground=OK)

    s.configure("TLabelframe", background=BG, bordercolor=BORDER, relief="solid", borderwidth=1)
    s.configure("TLabelframe.Label", background=BG, foreground=AMBER, font=(family, -round(13 * scale), "bold"))

    s.configure("TButton", background=RAISED, foreground=FG, bordercolor=BORDER, padding=(px(14), px(7)), relief="flat")
    s.map(
        "TButton",
        background=[("disabled", PANEL), ("pressed", BORDER), ("active", "#26365a")],
        bordercolor=[("focus", ACCENT)],
    )
    s.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", bordercolor=ACCENT, padding=(px(22), px(9)), font=(family, -round(13 * scale), "bold"))
    s.map(
        "Accent.TButton",
        background=[("disabled", RAISED), ("pressed", ACCENT_DOWN), ("active", ACCENT_HOVER)],
        foreground=[("disabled", DISABLED)],
        bordercolor=[("disabled", BORDER)],
    )
    s.configure("Danger.TButton", background="#3a1d24", foreground="#ff9a8f", bordercolor="#5a2a33")
    s.map("Danger.TButton", background=[("active", "#52262f"), ("pressed", "#3a1d24")])

    for name in ("TCheckbutton", "TRadiobutton"):
        s.configure(name, background=BG, foreground=FG, indicatorbackground=FIELD, indicatorforeground="#ffffff")
        s.map(
            name,
            background=[("active", BG)],
            foreground=[("disabled", DISABLED)],
            indicatorbackground=[("disabled", PANEL), ("selected", ACCENT), ("pressed", RAISED)],
            indicatorforeground=[("disabled", DISABLED)],
        )

    s.configure("TEntry", fieldbackground=FIELD, foreground=FG, bordercolor=BORDER, padding=px(6))
    s.map(
        "TEntry",
        fieldbackground=[("disabled", PANEL)],
        bordercolor=[("focus", ACCENT)],
        lightcolor=[("focus", ACCENT)],
        darkcolor=[("focus", ACCENT)],
    )
    s.configure("TSpinbox", fieldbackground=FIELD, foreground=FG, bordercolor=BORDER, arrowcolor=FG, padding=px(5))
    s.configure("TCombobox", fieldbackground=FIELD, background=RAISED, foreground=FG, arrowcolor=FG, padding=px(6))
    s.map(
        "TCombobox",
        fieldbackground=[("disabled", PANEL), ("readonly", FIELD)],
        foreground=[("disabled", DISABLED)],
        background=[("active", "#26365a")],
        arrowcolor=[("disabled", DISABLED)],
        bordercolor=[("focus", ACCENT)],
        selectbackground=[("readonly", FIELD)],
        selectforeground=[("readonly", FG)],
    )

    s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=FG, rowheight=px(28), borderwidth=0)
    s.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", "#ffffff")])
    s.configure("Treeview.Heading", background=RAISED, foreground=FG, relief="flat", padding=(px(8), px(7)), font=(family, -round(13 * scale), "bold"))
    s.map("Treeview.Heading", background=[("active", "#26365a")])

    s.configure("TScrollbar", background=RAISED, troughcolor=BG, bordercolor=BG, arrowcolor=MUTED, relief="flat")
    s.map("TScrollbar", background=[("active", "#33456b")])

    s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=FIELD, bordercolor=BG, lightcolor=ACCENT, darkcolor=ACCENT, thickness=px(8))
    s.configure("TSeparator", background=BORDER)
    dark_titlebar(root)
    return family


def center_on(window: tk.Toplevel, parent: tk.Misc, width: int, height: int) -> None:
    x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 3)
    window.geometry(f"{width}x{height}+{x}+{y}")


def modal(window: tk.Toplevel) -> None:
    """Make a dialog modal (best effort: some window managers refuse a grab before the window is mapped)."""
    try:
        window.wait_visibility()
        window.grab_set()
    except tk.TclError:
        pass


def style_text(widget: tk.Text) -> None:
    widget.configure(
        bg=FIELD,
        fg=FG,
        insertbackground=FG,
        selectbackground=SELECT,
        relief="flat",
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=BORDER,
        padx=8,
        pady=6,
    )
