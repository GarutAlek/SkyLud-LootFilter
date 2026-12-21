"""Темы приложения хранятся отдельно от оформления предметов в игре."""

import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

from . import APP_NAME, service

PREFERENCES = service.PROFILES / "interface.json"
DEFAULT = "Hybrid"


@dataclass(frozen=True)
class Palette:
    bg: str
    panel: str
    field: str
    line: str
    text: str
    muted: str
    accent: str
    hover: str
    selected: str
    title: str


THEMES = {
    "Dark Fantasy": Palette(
        "#100e0d",
        "#211914",
        "#30241b",
        "#67482e",
        "#f4e3c9",
        "#c7ad8d",
        "#edbc68",
        "#4b3422",
        "#704326",
        "Georgia",
    ),
    "Modern Dark": Palette(
        "#0c1120",
        "#151d30",
        "#202b42",
        "#30415d",
        "#f0f5ff",
        "#a8bad4",
        "#76daca",
        "#283c56",
        "#185765",
        "Segoe UI",
    ),
    "Hybrid": Palette(
        "#101114",
        "#191b21",
        "#252831",
        "#393e49",
        "#ece9e2",
        "#b2b6c1",
        "#ebba65",
        "#363b46",
        "#594632",
        "Segoe UI",
    ),
}


def preferred():
    try:
        name = service.read(PREFERENCES).get("theme")
        return name if name in THEMES else DEFAULT
    except (OSError, ValueError, AttributeError, TypeError):
        return DEFAULT


def apply(root, name):
    p = THEMES[name]
    root.palette = p
    root.configure(background=p.bg)
    style = ttk.Style(root)
    if style.theme_use() != "clam":
        style.theme_use("clam")
    body = ("Segoe UI", 9)
    bold = ("Segoe UI", 9, "bold")
    style.configure(
        ".",
        font=body,
        background=p.bg,
        foreground=p.text,
        bordercolor=p.line,
        lightcolor=p.bg,
        darkcolor=p.bg,
        troughcolor=p.bg,
        focuscolor=p.accent,
        selectbackground=p.selected,
        selectforeground=p.text,
        arrowcolor=p.text,
    )
    style.configure("TFrame", background=p.bg)
    style.configure("TLabel", background=p.bg, foreground=p.text)
    style.configure("Muted.TLabel", foreground=p.muted)
    style.configure("Title.TLabel", font=(p.title, 13, "bold"), foreground=p.accent)
    style.configure("Section.TLabel", font=(p.title, 11, "bold"))
    style.configure("TSeparator", background=p.line)
    style.configure(
        "TButton",
        font=body,
        padding=(9, 6),
        borderwidth=1,
        background=p.field,
        bordercolor=p.line,
        lightcolor=p.field,
        darkcolor=p.field,
    )
    style.map(
        "TButton",
        foreground=[("disabled", p.muted), ("active", p.accent)],
        background=[("pressed", p.selected), ("active", p.hover)],
        bordercolor=[("active", p.accent)],
        lightcolor=[("active", p.hover)],
        darkcolor=[("active", p.hover)],
    )
    style.configure(
        "Primary.TButton",
        font=bold,
        background=p.accent,
        foreground=p.bg,
        bordercolor=p.accent,
        lightcolor=p.accent,
        darkcolor=p.accent,
        padding=(12, 8),
    )
    style.map(
        "Primary.TButton",
        background=[("active", p.text)],
        foreground=[("active", p.bg)],
        lightcolor=[("active", p.text)],
        darkcolor=[("active", p.text)],
    )
    style.configure(
        "TCheckbutton",
        background=p.bg,
        foreground=p.text,
        indicatorbackground=p.field,
        indicatorforeground=p.accent,
    )
    style.map(
        "TCheckbutton",
        background=[("active", p.bg)],
        foreground=[("active", p.accent)],
        indicatorbackground=[("selected", p.accent), ("active", p.hover)],
        indicatorforeground=[("selected", p.bg)],
    )
    for kind in ("TCombobox", "TEntry", "TSpinbox"):
        style.configure(
            kind,
            padding=5,
            foreground=p.text,
            insertcolor=p.text,
            fieldbackground=p.field,
            background=p.field,
            arrowcolor=p.accent,
            lightcolor=p.field,
            darkcolor=p.field,
            bordercolor=p.line,
        )
        style.map(
            kind,
            fieldbackground=[("readonly", p.field), ("disabled", p.panel)],
            foreground=[("disabled", p.muted), ("readonly", p.text)],
            background=[("active", p.hover), ("readonly", p.field)],
            bordercolor=[("focus", p.accent)],
            arrowcolor=[("active", p.text)],
            selectbackground=[("readonly", p.field)],
            selectforeground=[("readonly", p.text)],
        )
    style.configure(
        "Treeview",
        background=p.panel,
        fieldbackground=p.panel,
        foreground=p.text,
        rowheight=28,
        bordercolor=p.line,
        lightcolor=p.panel,
        darkcolor=p.panel,
    )
    style.map("Treeview", background=[("selected", p.selected)], foreground=[("selected", "#ffffff")])
    style.configure(
        "Treeview.Heading",
        padding=(4, 7),
        font=bold,
        foreground=p.muted,
        background=p.field,
        bordercolor=p.field,
        lightcolor=p.field,
        darkcolor=p.field,
    )
    style.map("Treeview.Heading", background=[("active", p.hover)], foreground=[("active", p.accent)])
    for axis in ("Horizontal", "Vertical"):
        kind = axis + ".TScrollbar"
        style.configure(
            kind,
            background=p.line,
            troughcolor=p.panel,
            arrowcolor=p.muted,
            darkcolor=p.line,
            lightcolor=p.line,
            bordercolor=p.panel,
            arrowsize=12,
        )
        style.map(kind, background=[("active", p.hover)])
    for option, value in {
        "background": p.field,
        "foreground": p.text,
        "selectBackground": p.selected,
        "selectForeground": p.text,
    }.items():
        root.option_add("*TCombobox*Listbox." + option, value)
    for option, value in {
        "background": p.bg,
        "foreground": p.text,
        "troughColor": p.field,
        "activeBackground": p.accent,
        "highlightThickness": 0,
    }.items():
        root.option_add("*Scale." + option, value)
    root.option_add("*Toplevel.background", p.bg)
    return p


def refresh_lists(widget, p):
    # Tcl создаёт список при первом раскрытии и сохраняет старые цвета после смены темы.
    for child in widget.winfo_children():
        if isinstance(child, ttk.Combobox):
            path = str(child) + ".popdown.f.l"
            if child.tk.call("winfo", "exists", path):
                child.tk.call(
                    path,
                    "configure",
                    "-background",
                    p.field,
                    "-foreground",
                    p.text,
                    "-selectbackground",
                    p.selected,
                    "-selectforeground",
                    p.text,
                )
        if isinstance(child, ttk.Frame):
            refresh_lists(child, p)


def draw_brand(canvas, name):
    p = THEMES[name]
    canvas.configure(bg=p.bg)
    canvas.delete("all")
    modern = name == "Modern Dark"
    if modern:
        for i, width in enumerate((29, 21, 13)):
            canvas.create_rectangle(
                16 - width / 2, 8 + 8 * i, 16 + width / 2, 12 + 8 * i, fill=p.accent, outline=""
            )
    else:
        canvas.create_polygon(18, 1, 33, 18, 18, 35, 3, 18, fill=p.panel, outline=p.accent, width=2)
        canvas.create_polygon(18, 7, 24, 18, 18, 29, 12, 18, fill=p.accent)
        if name == "Dark Fantasy":
            canvas.create_line(0, 5, 18, 22, 36, 5, fill=p.accent)
            canvas.create_line(0, 31, 18, 14, 36, 31, fill=p.accent)
    # Две строки помещаются рядом с выбором профиля даже при узком окне.
    brand, product = APP_NAME.split(" ", 1)
    canvas.create_text(45, 10, text=brand, anchor="w", font=(p.title, -17, "bold"), fill=p.accent)
    canvas.create_text(45, 28, text=product, anchor="w", font=("Segoe UI", -14, "bold"), fill=p.text)


class TierCard(tk.Canvas):
    """Кнопка выбора тира со счётчиком предметов в текущей выборке."""

    def __init__(self, parent, label, command):
        super().__init__(
            parent, highlightthickness=0, width=95, height=48, takefocus=True, cursor="hand2"
        )
        self.label = label
        self.count = 0
        self.active = self.hover = False
        for event in ("<Button-1>", "<Return>", "<space>"):
            self.bind(event, lambda _: command())
        for event in ("<Enter>", "<FocusIn>"):
            self.bind(event, lambda _: self.highlight(True))
        for event in ("<Leave>", "<FocusOut>"):
            self.bind(event, lambda _: self.highlight(False))
        self.bind("<Configure>", lambda _: self.paint())

    def highlight(self, value):
        self.hover = value
        self.paint()

    def paint(self):
        p = self.winfo_toplevel().palette
        w = self.winfo_width()
        self.delete("all")
        bg = p.selected if self.active else p.hover if self.hover else p.panel
        self.configure(bg=p.bg)
        edge = p.accent if self.active or self.hover else p.line
        if p == THEMES["Modern Dark"]:
            self.create_polygon(
                8,
                1,
                w - 8,
                1,
                w - 1,
                1,
                w - 1,
                8,
                w - 1,
                40,
                w - 1,
                47,
                w - 8,
                47,
                8,
                47,
                1,
                47,
                1,
                40,
                1,
                8,
                1,
                1,
                smooth=True,
                fill=bg,
                outline=edge,
            )
        else:
            self.create_rectangle(1, 1, w - 2, 46, fill=bg, outline=edge)
            if p.title == "Georgia":
                for x in (6, w - 7):
                    self.create_polygon(x, 2, x + 4, 6, x, 10, x - 4, 6, fill=p.accent)
            else:
                self.create_line(2, 9, 2, 39, width=2, fill=p.accent)
        self.create_text(13, 23, text=self.label, anchor="w", fill=p.text, font=(p.title, 10, "bold"))
        self.create_text(
            w - 13, 23, text=str(self.count), anchor="e", fill=p.accent, font=("Segoe UI", 12, "bold")
        )
