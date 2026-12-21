"""Главное окно редактора. Все изменения до сохранения живут в текущем профиле в памяти."""

import tkinter as tk
from collections import Counter
from concurrent.futures import CancelledError, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from queue import SimpleQueue
from threading import Event
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import APP_NAME, __version__, release, service, themes
from .endgame import WAYSTONE_TIERS, gold_blocks
from .engine import (
    base_tiers,
    change_tiers,
    item_tiers,
    parse_minimum,
    thresholds,
    tier_keys,
)
from .equipment_editor import EquipmentEditor
from .icons import Icons, missing_icons, window_icon
from .menus import Menus
from .style_editor import StyleEditor, parse


def tier_label(key):
    if key and key.startswith("tier_") and key[5:].isdigit():
        return f"Тир {key[5:]}"
    return {"tier_Hide": "Скрыты", "tier_exception": "Исключение"}.get(key, "—")


CURRENCIES = {"Divine Orb": "divine", "Exalted Orb": "exalted", "Chaos Orb": "chaos"}


def display_unit(prices, currency):
    """Сколько Divine Orb стоит одна единица выбранной валюты в этой лиге."""
    if currency == "divine":
        return 1.0
    value = prices.get("Currency", {}).get(currency, {}).get("price")
    return value if value and 0 < value < float("inf") else None


@dataclass(frozen=True)
class ItemRow:
    name: str
    price: float | None
    id: str
    flag: bool
    tier: str
    base_tier: str
    category: str
    hidden: bool

    @property
    def iid(self):
        # При общем поиске один ID может встретиться в нескольких категориях.
        return f"{self.category}:{self.id}"

    def values(self, unit):
        price = "—" if self.price is None or unit is None else f"{self.price / unit:.7g}"
        return (
            self.name,
            price,
            self.id,
            "Да" if self.flag else "",
            self.tier,
            self.base_tier,
            self.category,
        )

    def tags(self):
        if self.flag:
            return ("exception",)
        return ("hidden",) if self.hidden else ()


class Editor(Menus):
    def __init__(self, root, *, offline=False):
        self.root = root
        self.install_menus()
        self.timer = None
        self.busy = False
        self.cancel = Event()
        self.progress_queue = SimpleQueue()
        window_icon(root)
        root.geometry("1240x760" if root.winfo_screenheight() > 800 else "1200x700")
        root.minsize(1060, 620)
        self.theme = tk.StringVar(value=themes.preferred())
        themes.apply(root, self.theme.get())
        self.active_tier = None
        self.item_styles = {}
        self.pool = ThreadPoolExecutor(max_workers=1)
        try:
            self.settings = service.profile()
            if not self.settings["categories"]:
                raise ValueError("В профиле нет категорий")
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as error:
            service.LOG.exception("Не удалось открыть активный профиль")
            self.settings = service.upgrade_profile(service.read(service.DEFAULT))
            self.settings["profile_name"] = "recovery"
            while self.settings["profile_name"] in service.profile_names():
                self.settings["profile_name"] += "_"
            messagebox.showwarning(
                "Восстановление",
                f"Ошибка чтения профиля: {error}\nОткрыты стандартные настройки. Выберите «Профили → Восстановить из копии…».",
            )
        self.groups = self.settings["categories"]
        self.leagues = service.leagues()
        self.query = tk.StringVar()
        self.only = tk.BooleanVar()
        self.sort = "price"
        self.reverse = True
        self.bindings = []

        panel = ttk.Frame(root, padding=18)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(1, weight=1)
        top = ttk.Frame(panel)
        top.grid(row=0, columnspan=2, sticky="ew", pady=(0, 9))
        brand_row = ttk.Frame(top)
        brand_row.pack(fill="x")
        self.brand = tk.Canvas(brand_row, width=158, height=37, highlightthickness=0)
        self.brand.pack(side="left")
        ttk.Label(brand_row, text="Профиль").pack(side="left", padx=(4, 6))
        self.profile_box = ttk.Combobox(
            brand_row, state="readonly", width=18, values=service.profile_names()
        )
        self.show_profile_name()
        self.profile_box.pack(side="left")
        self.profile_box.bind("<<ComboboxSelected>>", self.switch_profile)
        ttk.Button(brand_row, text="Сохранить как…", command=self.save_as).pack(side="left", padx=6)
        ttk.Button(brand_row, text="Собрать фильтр", style="Primary.TButton", command=self.build).pack(
            side="right", padx=(8, 0)
        )
        ttk.Button(brand_row, text="Сохранить", command=self.save).pack(side="right", padx=(20, 0))
        self.theme_box = ttk.Combobox(
            brand_row, textvariable=self.theme, state="readonly", width=16, values=list(themes.THEMES)
        )
        self.theme_box.pack(side="right")
        self.theme_box.bind("<<ComboboxSelected>>", self.change_theme)
        ttk.Label(brand_row, text="Тема", style="Muted.TLabel").pack(side="right", padx=10)
        ttk.Separator(top).pack(fill="x", pady=6)
        bar = ttk.Frame(top)
        bar.pack(fill="x")
        ttk.Label(bar, text="Лига").pack(side="left")
        self.league = ttk.Combobox(bar, state="readonly", values=list(self.leagues), width=29)
        self.league.pack(side="left", padx=8)
        if self.leagues:
            slug = (
                service.selected_league(self.settings, self.leagues)
                if self.prefs.get("remember", True)
                else next(iter(self.leagues.values()))
            )
            self.league.set(next(k for k, v in self.leagues.items() if v == slug))
        self.league.bind("<<ComboboxSelected>>", self.load)
        self.actions = [self.profile_box]
        for label, fn in [
            ("Обновить лиги", self.update_leagues),
            ("Обновить категорию", lambda: self.download(self.category.get())),
            ("Обновить все категории", lambda: self.download(None)),
        ]:
            button = ttk.Button(bar, text=label, command=fn)
            button.pack(side="left", padx=3)
            self.actions.append(button)

        ttk.Button(bar, text="Экипировка…", command=lambda: EquipmentEditor(root, self.settings)).pack(
            side="right"
        )
        ttk.Button(bar, text="Waystones и золото…", command=self.edit_waystones).pack(side="right", padx=5)
        left = ttk.Frame(panel, padding=(0, 0, 18, 0))
        left.grid(row=1, column=0, sticky="ns")
        ttk.Label(left, text="Категория", style="Title.TLabel").pack(anchor="w")
        self.category = ttk.Combobox(left, state="readonly", values=list(self.groups), width=28)
        self.category.pack(fill="x", pady=(6, 10))
        self.category.current(0)
        self.category.bind("<<ComboboxSelected>>", self.select)
        heading = ttk.Frame(left)
        heading.pack(fill="x")
        ttk.Label(heading, text="Минимальная цена", style="Section.TLabel").pack(side="left")
        ttk.Button(heading, text="+ Тир", command=self.modify_tiers).pack(side="right")
        viewport = ttk.Frame(left)
        viewport.pack(fill="x", pady=6)
        self.tier_canvas = tk.Canvas(viewport, highlightthickness=0, width=1, height=1)
        self.tier_canvas.pack(side="left", fill="x", expand=True)
        self.tier_scroll = ttk.Scrollbar(viewport, command=self.tier_canvas.yview)
        self.tier_canvas.configure(yscrollcommand=self.tier_scroll.set)
        self.fields = ttk.Frame(self.tier_canvas)
        self.tier_canvas.create_window(0, 0, anchor="nw", window=self.fields)
        ttk.Label(left, text="Ниже последнего порога — скрыть").pack(anchor="w")
        self.warning = ttk.Label(left, foreground="#ff9982", wraplength=265)
        self.warning.pack(anchor="w")
        ttk.Separator(left).pack(fill="x", pady=7)
        ttk.Button(
            left, text="Стиль исключений", command=lambda: self.edit_style("tier_exception")
        ).pack(fill="x", pady=3)
        self.exceptions = tk.StringVar()
        ttk.Label(left, text="Исключения по ID").pack(anchor="w")
        ttk.Entry(left, textvariable=self.exceptions).pack(fill="x", pady=6)
        ttk.Label(left, text="Двойной щелчок меняет исключение", style="Muted.TLabel").pack(anchor="w")

        self.preview = tk.Canvas(left, height=76, width=1, highlightthickness=0, bg=root.palette.panel)
        self.preview.pack(fill="both", expand=True, pady=(8, 0))
        self.preview.bind("<Configure>", self.preview_item)
        right = ttk.Frame(panel)
        right.grid(row=1, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        header = ttk.Frame(right)
        header.grid(row=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.strip = ttk.Frame(header)
        self.strip.pack(fill="x", pady=(0, 10))
        self.cards = {}
        self.card_start = 0
        prices_bar = ttk.Frame(header)
        prices_bar.pack(fill="x", pady=(0, 8))
        ttk.Label(prices_bar, text="Валюта цен").pack(side="left")
        self.currency = ttk.Combobox(prices_bar, state="readonly", width=14, values=list(CURRENCIES))
        self.currency.pack(side="left", padx=8)
        saved = self.settings.get("display_currency", "divine")
        self.currency.current(
            next((i for i, code in enumerate(CURRENCIES.values()) if code == saved), 0)
        )
        self.currency.bind("<<ComboboxSelected>>", self.draw)
        self.rate = ttk.Label(prices_bar)
        self.rate.pack(side="left")
        tools = ttk.Frame(header)
        tools.pack(fill="x")
        ttk.Label(tools, text="Поиск по всем категориям").pack(side="left")
        ttk.Entry(tools, textvariable=self.query).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(tools, text="Все предметы", command=self.show_all).pack(side="left")
        ttk.Checkbutton(
            tools, text="Только исключения", variable=self.only, command=self.only_exceptions
        ).pack(side="left", padx=6)
        self.table = ttk.Treeview(
            right,
            columns=("name", "price", "id", "flag", "tier", "base_tier", "category"),
            displaycolumns=("name", "price", "tier", "id", "flag"),
            show="headings",
        )
        self.icons = Icons(self.table)
        self.table.grid(row=1, column=0, sticky="nsew")
        for key, title, size in [
            ("category", "Категория", 155),
            ("name", "Предмет", 220),
            ("price", "Divine Orb", 110),
            ("id", "ID", 185),
            ("flag", "Исключение", 100),
            ("tier", "Тир предмета", 112),
            ("base_tier", "Тир базы в фильтре", 149),
        ]:
            self.table.heading(key, text=title, command=lambda k=key: self.order(k))
            self.table.column(
                key,
                width=size,
                stretch=key in ("name", "id"),
                anchor={"price": "e", "flag": "center"}.get(key, "w"),
            )
        scroll = ttk.Scrollbar(right, command=self.table.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(right, orient="horizontal", command=self.table.xview)
        horizontal.grid(row=2, column=0, sticky="ew")
        self.table.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.change_theme()
        self.table.bind("<Double-1>", self.toggle)
        self.table.bind("<<TreeviewSelect>>", self.preview_item)
        bottom = ttk.Frame(right)
        bottom.grid(row=3, columnspan=2, sticky="ew", pady=(10, 0))
        self.count = ttk.Label(bottom)
        self.count.pack(side="left")
        for title, add in [("Убрать из исключений", False), ("В исключения", True)]:
            ttk.Button(bottom, text=title, command=lambda a=add: self.change(a)).pack(side="right")
        destination = ttk.Frame(panel)
        destination.grid(row=2, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Label(destination, text="Папка фильтра").pack(side="left")
        self.folder = tk.StringVar(value=str(service.output_path(self.settings).parent))
        ttk.Entry(destination, textvariable=self.folder, state="readonly").pack(
            side="left", fill="x", expand=True, padx=8
        )
        ttk.Button(destination, text="Выбрать папку…", command=self.choose_folder).pack(side="left")
        ttk.Button(destination, text="По умолчанию", command=self.reset_folder).pack(side="left", padx=4)
        footer = ttk.Frame(panel)
        footer.grid(row=3, columnspan=2, sticky="ew", pady=(8, 0))
        self.info = ttk.Label(footer, style="Muted.TLabel")
        self.info.pack(side="right")
        self.stop_button = ttk.Button(footer, text="Отменить", command=self.cancel.set)
        self.progress = ttk.Progressbar(footer, length=135)
        self.status = ttk.Label(footer, style="Muted.TLabel", width=1)
        self.status.pack(side="left", fill="x", expand=True)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-s>", lambda _: self.save())
        root.bind("<Control-Return>", lambda _: self.build())
        self.prices = {}
        self.fallback_icons = {}
        self.select()
        self.load()
        self.query.trace_add("write", self.search_changed)
        self.exceptions.trace_add("write", self.draw)
        self.baseline = self.snapshot()
        self.update_title()
        if offline:
            return
        if not service.has_profiles():
            self.new_profile(first=True)
        self.schedule_refresh()
        if self.prefs.get("startup", True):
            self.update_leagues(startup=True)

    def update_title(self):
        marker = " *" if self.snapshot() != self.baseline else ""
        self.root.title(f"{self.settings['profile_name']}{marker} — {APP_NAME}")
        self.title_timer = self.root.after(500, self.update_title)

    def confirm_changes(self):
        if self.snapshot() == self.baseline:
            return True
        answer = messagebox.askyesnocancel(
            "Профиль",
            f"Сохранить изменения профиля «{self.settings['profile_name']}»?",
            parent=self.root,
        )
        return answer is not None and (not answer or self.save())

    def close(self):
        if not self.confirm_changes():
            return
        self.cancel.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.after_cancel(self.title_timer)
        if self.timer:
            self.root.after_cancel(self.timer)
        self.root.destroy()

    def schedule_refresh(self):
        if self.timer:
            self.root.after_cancel(self.timer)
        self.timer = None
        minutes = self.prefs.get("interval", 0)
        if minutes in (30, 60, 120, 240):
            self.timer = self.root.after(minutes * 60000, self.timed_refresh)

    def timed_refresh(self):
        self.timer = None
        self.schedule_refresh()
        if self.busy or self.root.grab_current() or self.root.state() == "withdrawn":
            return
        if self.leagues:
            self.download(None, automatic=True)
        else:
            self.update_leagues(startup=True)

    def edit_waystones(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Waystones и золото")
        dialog.transient(self.root)
        window_icon(dialog)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=16)
        body.pack()
        ttk.Label(body, text="Waystones · видимые тиры", style="Section.TLabel").pack(anchor="w")
        visible = self.settings.get("visible_waystones", WAYSTONE_TIERS)
        flags = {n: tk.BooleanVar(dialog, value=n in visible) for n in WAYSTONE_TIERS}
        grid = ttk.Frame(body)
        grid.pack(fill="x", pady=12)
        for n, flag in flags.items():
            row, col = divmod(n - 1, 4)
            grid.columnconfigure(col, weight=1)
            label = "T16+" if n == 16 else f"T{n}"
            ttk.Checkbutton(grid, text=label, variable=flag).grid(
                row=row, column=col, sticky="w", pady=4
            )

        def preset(minimum):
            for n, flag in flags.items():
                flag.set(n >= minimum)

        gold_minimum = tk.StringVar(dialog, value=str(self.settings.get("gold_minimum", 1)))
        hidden = tk.BooleanVar(dialog, value=self.settings.get("hide_gold", False))

        def update_gold():
            entry.configure(state="disabled" if hidden.get() else "normal")

        def apply():
            text = gold_minimum.get().strip()
            value = int(text) if text.isdecimal() and len(text) <= 10 else 0
            if hidden.get() and not 1 <= value <= 2_147_483_647:
                value = self.settings.get("gold_minimum", 1)
            try:
                gold_blocks(value, hidden.get())
            except ValueError as error:
                messagebox.showerror("Золото", str(error), parent=dialog)
                entry.focus_set()
                return
            self.settings["gold_minimum"] = value
            self.settings["hide_gold"] = hidden.get()
            self.settings["visible_waystones"] = [n for n, flag in flags.items() if flag.get()]
            dialog.destroy()

        presets = ttk.Frame(body)
        presets.pack(fill="x")
        for label, minimum in [("Все", 1), ("Только T15+", 15), ("Скрыть все", 17)]:
            ttk.Button(presets, text=label, command=lambda m=minimum: preset(m)).pack(
                side="left", padx=3
            )
        ttk.Separator(body).pack(fill="x", pady=12)
        ttk.Label(body, text="Золото", style="Section.TLabel").pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=6)
        ttk.Label(row, text="Показывать кучки от").pack(side="left")
        entry = ttk.Entry(row, textvariable=gold_minimum, width=12)
        entry.pack(side="left", padx=8)
        ttk.Label(row, text="ед. включительно").pack(side="left")
        ttk.Checkbutton(
            body, text="Скрыть золото", variable=hidden, command=update_gold
        ).pack(anchor="w")
        update_gold()
        ttk.Separator(body).pack(fill="x", pady=12)
        ttk.Button(body, text="Применить", style="Primary.TButton", command=apply).pack(side="right")
        ttk.Button(body, text="Отмена", command=dialog.destroy).pack(side="right", padx=6)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()

    def change_theme(self, event=None):
        name = self.theme.get()
        palette = themes.apply(self.root, name)
        themes.draw_brand(self.brand, name)
        themes.refresh_lists(self.root, palette)
        self.table.tag_configure("exception", background=palette.hover, foreground=palette.accent)
        self.table.tag_configure("hidden", foreground=palette.muted)
        for card in self.cards.values():
            card.paint()
        if event is not None:
            try:
                service.save_json(themes.PREFERENCES, {"theme": name})
            except OSError as error:
                messagebox.showwarning("Не удалось сохранить тему", str(error))

    def toggle_tier(self, key):
        self.active_tier = None if self.active_tier == key else key
        self.only.set(False)
        self.draw()
        self.table.yview_moveto(0)

    def only_exceptions(self):
        self.active_tier = None
        self.draw()

    def commit(self):
        for target, amount, unit, visible in self.bindings:
            target["minimum"] = f"{amount.get().strip()} {unit.get()}"
            target["visible"] = visible.get()
        if self.bindings:
            self.group["exceptions"] = sorted(self.ids())

    def ids(self):
        return {s.strip() for s in self.exceptions.get().split(",") if s.strip()}

    def scroll_tiers(self, event):
        self.tier_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def modify_tiers(self, remove=None):
        self.commit()
        if remove and not messagebox.askyesno(
            "Удалить тир",
            f"{self.category.get()} · Удалить «{tier_label(remove)}» вместе с его стилем?",
            parent=self.root,
        ):
            return
        try:
            change_tiers(self.group, remove)
        except ValueError as error:
            messagebox.showerror("Тиры", str(error), parent=self.root)
            return
        self.select()
        if not remove:
            self.tier_canvas.yview_moveto(1)
            self.page_cards(len(self.cards))

    def page_cards(self, offset):
        size = 4
        self.card_start = max(0, min(self.card_start + offset, len(self.cards) - size))
        for card in self.cards.values():
            card.grid_remove()
        for i, card in enumerate(list(self.cards.values())[self.card_start : self.card_start + size]):
            card.grid(row=0, column=i + 1, sticky="ew", padx=2)
        self.prev_cards.configure(state="normal" if self.card_start else "disabled")
        self.next_cards.configure(
            state="normal" if self.card_start + size < len(self.cards) else "disabled"
        )

    def sync_cards(self, keys):
        if list(self.cards) == keys:
            return
        for child in self.strip.winfo_children():
            child.destroy()
        self.cards = {
            key: themes.TierCard(self.strip, tier_label(key), lambda k=key: self.toggle_tier(k))
            for key in keys
        }
        self.prev_cards = ttk.Button(self.strip, text="‹", width=2, command=lambda: self.page_cards(-4))
        self.next_cards = ttk.Button(self.strip, text="›", width=2, command=lambda: self.page_cards(4))
        if len(keys) > 4:
            self.prev_cards.grid(row=0, column=0)
            self.next_cards.grid(row=0, column=5)
        for i in range(1, 5):
            self.strip.columnconfigure(
                i, weight=int(i <= len(keys)), uniform="cards" if i <= len(keys) else ""
            )
        self.page_cards(0)

    def select(self, event=None):
        self.commit()
        self.group = self.groups[self.category.get()]
        for child in self.fields.winfo_children():
            child.destroy()
        self.bindings = []
        for col, title in enumerate(("Тир", "Цена от", "Валюта", "Показ")):
            ttk.Label(self.fields, text=title).grid(row=0, column=col, padx=4)
        keys = tier_keys(self.group)
        self.card_start = 0
        for row, key in enumerate(keys, 1):
            tier = self.group["tiers"][key]
            number, code = tier["minimum"].rsplit(" ", 1)
            amount = tk.StringVar(value=number)
            unit = tk.StringVar(value=code)
            visible = tk.BooleanVar(value=tier["visible"])
            self.bindings.append((tier, amount, unit, visible))
            ttk.Label(self.fields, text=str(row)).grid(row=row, column=0)
            ttk.Entry(self.fields, textvariable=amount, width=9).grid(row=row, column=1, padx=4, pady=4)
            ttk.Combobox(
                self.fields,
                textvariable=unit,
                values=list(CURRENCIES.values()),
                state="readonly",
                width=9,
            ).grid(row=row, column=2, padx=4)
            ttk.Checkbutton(self.fields, variable=visible).grid(row=row, column=3)
            ttk.Button(
                self.fields, text="Стиль", width=7, command=lambda k=key: self.edit_style(k)
            ).grid(row=row, column=4, padx=2)
            ttk.Button(
                self.fields,
                text="−",
                width=2,
                state="normal" if len(keys) > 1 else "disabled",
                command=lambda k=key: self.modify_tiers(k),
            ).grid(row=row, column=5)
            for var in (amount, unit, visible):
                var.trace_add("write", self.draw)
        for widget in [self.fields, *self.fields.winfo_children()]:
            widget.bind("<MouseWheel>", self.scroll_tiers)
        self.fields.update_idletasks()
        width, height = self.fields.winfo_reqwidth(), self.fields.winfo_reqheight()
        shown = self.fields.grid_bbox(0, 0, 5, min(3, len(keys)))[3]
        self.tier_canvas.configure(width=width, height=shown, scrollregion=(0, 0, width, height))
        self.tier_canvas.yview_moveto(0)
        if len(keys) > 3:
            self.tier_scroll.pack(side="right", fill="y")
        else:
            self.tier_scroll.pack_forget()
        self.exceptions.set(", ".join(self.group["exceptions"]))
        self.show_all()
        self.page_cards(0)

    def edit_style(self, key):
        tier = self.group["tiers"][key]
        default = self.settings["styles"][tier["style"]][1:]
        sample = next(
            (
                self.table.set(k, "name")
                for k in self.table.get_children()
                if self.table.set(k, "category") == self.category.get()
                and self.table.set(k, "tier").split(" · ")[0] == tier_label(key)
            ),
            self.category.get(),
        )
        dialog = StyleEditor(
            self.root, f"{self.category.get()} · {tier_label(key)}", sample, tier, default
        )
        self.root.wait_window(dialog)
        self.preview_item()

    def show_all(self):
        self.active_tier = None
        self.only.set(False)
        self.query.set("")
        self.draw()

    def order(self, key):
        self.reverse = not self.reverse if key == self.sort else key == "price"
        self.sort = key
        self.draw()

    def search_changed(self, *_):
        self.draw()
        self.table.yview_moveto(0)

    @staticmethod
    def tier_title(group, key):
        title = tier_label(key)
        rule = group["tiers"].get(key, {})
        if "minimum" in rule and not rule.get("visible", True):
            return title + " · скрыт"
        return title

    def update_rate(self):
        table = self.table
        label = self.currency.get()
        code = CURRENCIES[label]
        unit = display_unit(self.prices, code)
        table.heading("price", text=label)
        if unit is None:
            hint = "Нет курса. Обновите категорию Currency."
        elif code == "divine":
            hint = ""
        else:
            hint = f"1 Divine Orb ≈ {1 / unit:.6g} {label}"
        self.rate.config(text=hint)
        return unit

    def collect_rows(self, categories, query):
        """Считаем тиры до фильтрации, чтобы поиск не менял итоговый тир общей базы."""
        only_exceptions = self.only.get()
        rows = []
        counts = Counter()
        total = 0
        warning = ""
        self.icons.sources = {}
        self.item_styles = {}
        for category in categories:
            group = self.groups[category]
            items = self.prices.get(category, {})
            if not items:
                continue
            total += len(items)
            try:
                assigned = item_tiers(group, items, self.prices.get("Currency", {}))
                resolved = base_tiers(group, items, assigned) if group["unique"] else {}
            except (ValueError, KeyError) as error:
                assigned, resolved = {}, {}
                if not warning:
                    warning = f"{category}: {error}"
            ids = set(group["exceptions"])
            for key, item in items.items():
                name = item["name"]
                if group["unique"] and item.get("basetype"):
                    name += f" ({item['basetype']})"
                if query and query not in (name + " " + key).casefold():
                    continue
                tier = assigned.get(key)
                # Карточки учитывают все совпадения, даже если открыт один тир.
                if tier:
                    counts[tier] += 1
                if only_exceptions and key not in ids:
                    continue
                if self.active_tier and tier != self.active_tier:
                    continue
                base = resolved.get(item.get("basetype"))
                row = ItemRow(
                    name=name,
                    price=item.get("price"),
                    id=key,
                    flag=key in ids,
                    tier=self.tier_title(group, tier),
                    base_tier=self.tier_title(group, base),
                    category=category,
                    hidden=tier == "tier_Hide",
                )
                self.icons.sources[row.iid] = item.get("icon") or self.fallback_icons.get(
                    (category, key)
                )
                self.item_styles[row.iid] = (name, group, base or tier)
                rows.append(row)
        return rows, counts, total, warning

    def configure_columns(self, rows, query):
        table = self.table
        unique = (
            any(self.groups[row.category]["unique"] for row in rows) if query else self.group["unique"]
        )
        columns = ("name",) + (("category",) if query else ()) + ("price", "tier")
        columns += (("base_tier",) if unique else ()) + ("id", "flag")
        if tuple(table["displaycolumns"]) != columns:
            table.configure(displaycolumns=columns)
            table.heading("name", text="Предмет (база)" if unique else "Предмет")
            table.heading("tier", text="Тир по цене" if unique else "Тир предмета")
            table.column("name", width=350 if unique else 220, minwidth=300 if unique else 150)
            table.column("id", width=145 if unique else 185, minwidth=90)
            table.xview_moveto(0)
        if self.sort not in columns:
            self.sort, self.reverse = "price", True

    def sort_rows(self, rows):
        if self.sort == "price":
            # Неоценённые предметы остаются внизу при обоих направлениях сортировки.
            rows.sort(key=lambda row: row.price if row.price is not None else -1, reverse=self.reverse)
            rows.sort(key=lambda row: row.price is None)
        else:
            rows.sort(key=lambda row: getattr(row, self.sort), reverse=self.reverse)

    def draw(self, *_):
        table = self.table
        unit = self.update_rate()
        pos = table.yview()[0]
        selected = table.selection()
        table.delete(*table.get_children())
        self.commit()
        query = self.query.get().strip().casefold()
        categories = self.groups if query else (self.category.get(),)
        keys = max((tier_keys(self.groups[c]) for c in categories), key=len)
        self.sync_cards([*keys, "tier_Hide"])
        if self.active_tier not in self.cards:
            self.active_tier = None
        rows, counts, total, warning = self.collect_rows(categories, query)
        self.warning.config(text=warning)
        for key, card in self.cards.items():
            card.active = self.active_tier == key
            card.count = counts[key] if counts else "—"
            card.paint()
        self.configure_columns(rows, query)
        self.sort_rows(rows)
        for row in rows:
            table.insert("", "end", iid=row.iid, values=row.values(unit), tags=row.tags())
        table.selection_set([key for key in selected if table.exists(key)])
        table.yview_moveto(pos)
        self.preview_item()
        self.count.config(
            text=f"Показано {len(rows)} из {total}" if total else "Нажмите «Обновить категорию»"
        )

    def preview_item(self, event=None):
        canvas = self.preview
        canvas.delete("all")
        canvas.config(bg=self.root.palette.panel)
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if height < 24:
            return
        selected = self.table.selection()
        item = self.item_styles.get(selected[0]) if selected else None
        if not item or not item[2]:
            canvas.create_text(
                width // 2,
                height // 2,
                text="Выберите предмет для просмотра",
                fill=self.root.palette.muted,
            )
            return
        name, group, key = item
        rule = group["tiers"][key]
        action, *style = self.settings["styles"][rule["style"]]
        hidden = action == "Hide" or not rule.get("visible", True)
        commands = parse(rule.get("design", style))

        def color(key, fallback):
            return "#" + bytes(map(int, commands[key][:3])).hex() if key in commands else fallback

        size = int(commands.get("SetFontSize", [35])[0])
        label = canvas.create_text(
            width // 2,
            height // 2 - 8 if height > 54 else height // 2,
            text=name,
            fill=color("SetTextColor", "#ffffff"),
            font=("Georgia", -max(8, int(size * 0.52))),
        )
        while canvas.bbox(label)[2] > width - 10 and len(name) > 5:
            name = name[:-2]
            canvas.itemconfigure(label, text=name + "…")
        x, y, w, h = canvas.bbox(label)
        box = canvas.create_rectangle(
            x - 6,
            y - 3,
            w + 6,
            h + 3,
            fill=color("SetBackgroundColor", "#161616"),
            outline=color("SetBorderColor", ""),
            width=2,
        )
        canvas.tag_lower(box)
        if height > 54:
            canvas.create_text(
                width // 2,
                h + 14,
                text="Скрыт" if hidden else tier_label(key),
                fill=self.root.palette.text,
            )

    def toggle(self, event):
        key = self.table.identify_row(event.y)
        if key and self.table.identify_region(event.x, event.y) in ("cell", "tree"):
            self.change(not self.table.set(key, "flag"), {key})

    def change(self, add, keys=None):
        self.commit()
        changes = {}
        for iid in keys or self.table.selection():
            category = self.table.set(iid, "category")
            changes.setdefault(category, set()).add(self.table.set(iid, "id"))
        for category, selected in changes.items():
            group = self.groups[category]
            ids = set(group["exceptions"])
            group["exceptions"] = sorted(ids | selected if add else ids - selected)
        # Обновляем поле после всех категорий: запись запускает перерисовку.
        self.exceptions.set(", ".join(self.group["exceptions"]))

    def set_prices(self, slug, prices):
        self.prices = prices
        dates = service.timestamps(slug)
        latest = max(
            (value for key, value in dates.items() if key in prices and isinstance(value, str)),
            default="",
        )
        try:
            stamp = datetime.fromisoformat(latest).strftime("%d.%m %H:%M")
        except ValueError:
            stamp = "нет даты"
        stale = len(release.stale_categories(slug, prices))
        warning = f" · устарело {stale}" if stale else ""
        self.info.config(
            text=f"{sum(map(len, prices.values()))} предм. · {stamp}{warning} · v{__version__}"
        )
        self.fallback_icons = missing_icons(prices, slug, self.leagues.values())

    def load(self, event=None):
        self.changes = []
        if not self.leagues:
            self.prices = {}
            self.show_all()
            self.info.config(text=f"v{__version__}")
            self.status.config(text="Обновите список лиг")
            return
        slug = self.leagues[self.league.get()]
        self.settings["league"] = slug
        self.set_prices(slug, service.prices_for(slug))
        self.status.config(text=f"В кэше категорий — {len(self.prices)}")
        self.show_all()

    def background(self, task, done, *, automatic=False, label="Загрузка с poe.ninja…"):
        if self.busy:
            return
        self.busy = True
        self.cancel.clear()
        self.menu.entryconfigure("Профили", state="disabled")
        for widget in self.actions + [self.league, self.category]:
            widget.state(["disabled"])
        self.status.config(text=label)
        # Сеть работает в фоне. Виджеты Tk обновляем только в главном потоке.
        future = self.pool.submit(task)

        def poll():
            while not self.progress_queue.empty():
                index, total, key = self.progress_queue.get()
                self.progress.config(maximum=total, value=index - 1)
                self.status.config(text=f"{index} из {total} · {key}")
            if self.cancel.is_set():
                self.status.config(text="Завершаем текущий запрос…")
            if not future.done():
                self.root.after(100, poll)
                return
            for widget in self.actions + [self.league, self.category]:
                widget.state(["!disabled"])
            self.busy = False
            self.menu.entryconfigure("Профили", state="normal")
            self.progress.pack_forget()
            self.stop_button.pack_forget()
            error = future.exception()
            if isinstance(error, CancelledError):
                self.status.config(text="Обновление отменено · цены остались прежними")
                return
            if error is None:
                done(future.result())
            else:
                service.LOG.warning("Сбой обновления: %s", type(error).__name__)
                fallback = "Показаны данные из кэша." if self.prices else "Нет сохранённых цен."
                self.status.config(text=f"Не удалось обновить данные poe.ninja. {fallback}")
                if not automatic:
                    messagebox.showerror("poe.ninja", str(error))

        poll()

    def update_leagues(self, startup=False):
        def done(leagues):
            previous = self.league.get()
            self.leagues = leagues
            self.league.configure(values=list(leagues))
            if (
                startup
                and self.prefs.get("remember", True)
                and self.settings.get("league") in leagues.values()
            ):
                self.league.set(next(k for k, v in leagues.items() if v == self.settings["league"]))
            elif startup or previous not in leagues:
                self.league.current(0)
            else:
                self.league.set(previous)
            self.load()
            if self.leagues and (startup or previous not in leagues):
                self.baseline["league"] = self.settings["league"]
            # Сначала выбираем актуальную лигу, затем обновляем только её цены.
            if startup:
                self.download(None, automatic=True)

        self.background(service.update_leagues, done, automatic=startup, label="Обновление списка лиг…")

    def download(self, category, *, automatic=False):
        if not self.leagues:
            self.status.config(text="Сначала обновите список лиг")
            return
        slug = self.settings["league"]
        name = self.league.get()

        if self.busy:
            return
        keys = list(self.groups)
        self.progress.config(value=0)
        self.stop_button.pack(side="right", before=self.status, padx=6)
        self.progress.pack(side="right", before=self.status, padx=4)

        def progress(index, total, key):
            self.progress_queue.put((index, total, key))

        def done(result):
            self.changes = release.price_changes(self.snapshot(), self.prices, result.prices)
            self.set_prices(slug, result.prices)
            self.draw()
            message = f"{name} · обновлено {len(result.updated)} · изменений {len(self.changes)}"
            if result.failed:
                missing = [k for k in result.failed if not result.prices.get(k)]
                message = f"Не обновлено {len(result.failed)} · без данных {len(missing)} · подробнее в журнале"
                if not automatic:
                    messagebox.showwarning(
                        "Неполное обновление",
                        "Не обновлены: "
                        + ", ".join(result.failed)
                        + (
                            "\n\nНет данных для сборки: " + ", ".join(missing)
                            if missing
                            else "\n\nДля этих категорий оставлены прежние цены."
                        ),
                    )
            self.status.config(text=message)

        self.background(
            lambda: service.refresh_prices(
                slug, category, categories=keys, progress=progress, cancel=self.cancel
            ),
            done,
            automatic=automatic,
            label=f"{name} · Обновление цен…",
        )

    def choose_folder(self):
        from pathlib import Path

        game = Path.home() / "Documents" / "My Games" / "Path of Exile 2"
        path = filedialog.askdirectory(
            parent=self.root,
            title=f"Папка для {service.output_path(self.settings).name}",
            initialdir=str(game)
            if game.is_dir() and not self.settings.get("output_dir")
            else self.folder.get(),
        )
        if path:
            self.settings["output_dir"] = path
            self.folder.set(str(service.output_path(self.settings).parent))
            self.status.config(text="Сохраните профиль или соберите фильтр для применения пути.")

    def reset_folder(self):
        self.settings.pop("output_dir", None)
        self.folder.set(str(service.OUTPUT.parent))
        self.status.config(text="Выбрана стандартная папка output. Сохраните профиль.")

    def snapshot(self):
        self.commit()
        state = deepcopy(self.settings)
        state["display_currency"] = CURRENCIES[self.currency.get()]
        for group in state["categories"].values():
            group["exceptions"] = sorted(set(group["exceptions"]))
        return state

    def show_profile_name(self):
        name = self.settings["profile_name"]
        self.profile_box.set(name)
        self.root.title(f"{name} — {APP_NAME}")

    def switch_profile(self, event=None):
        target = self.profile_box.get()
        current = self.settings["profile_name"]
        if current == target:
            return
        self.profile_box.set(current)
        if self.snapshot() != self.baseline:
            answer = messagebox.askyesnocancel(
                "Смена профиля",
                f"Сохранить изменения профиля «{current}» перед переключением?",
                parent=self.root,
            )
            if answer is None or (answer and not self.save()):
                return
        try:
            settings = service.profile(target)
            groups = settings["categories"]
            if not groups:
                raise ValueError("В профиле нет категорий")
            service.activate(target)
        except (OSError, ValueError, KeyError, TypeError) as error:
            messagebox.showerror("Не удалось открыть профиль", str(error))
            return
        self.open_settings(settings)

    def open_settings(self, settings):
        target = settings["profile_name"]
        groups = settings["categories"]
        self.profile_box.configure(values=service.profile_names())
        self.bindings = []
        self.settings = settings
        self.groups = groups
        self.show_profile_name()
        self.category.configure(values=list(groups))
        if self.category.get() not in groups:
            self.category.current(0)
        code = settings.get("display_currency", "divine")
        self.currency.set(
            next((label for label, unit in CURRENCIES.items() if unit == code), "Divine Orb")
        )
        self.folder.set(str(service.output_path(settings).parent))
        if self.leagues:
            league = service.selected_league(settings, self.leagues)
            self.league.set(next(k for k, v in self.leagues.items() if v == league))
        self.select()
        self.load()
        self.baseline = self.snapshot()
        self.status.config(text=f"Открыт профиль «{target}»")

    def new_profile(self, *, first=False):
        from .profile_wizard import ProfileWizard

        if first or self.confirm_changes():
            self.root.wait_window(ProfileWizard(self, first))

    def save_as(self):
        name = simpledialog.askstring(
            "Сохранить профиль как", "Имя профиля и фильтра без расширения", parent=self.root
        )
        if name is not None:
            self.save(name.strip())

    def save(self, new_name=None):
        self.commit()
        self.settings["display_currency"] = CURRENCIES[self.currency.get()]
        try:
            for name, group in self.groups.items():
                try:
                    currency = self.prices.get("Currency", {})
                    units = [parse_minimum(group["tiers"][k]["minimum"])[1] for k in tier_keys(group)]
                    # Без сети разрешаем сохранить настройки. Сборка всегда проверяет реальные курсы.
                    if all(unit == "divine" or currency.get(unit, {}).get("price") for unit in units):
                        thresholds(group, currency)
                    elif len(set(units)) == 1:
                        thresholds(group, {units[0]: {"price": 1}})
                except ValueError as error:
                    messagebox.showerror("Пороги тиров", f"{name} — {error}")
                    return False
            name = self.settings["profile_name"] if new_name is None else new_name
            service.save_profile(self.settings, name, create=new_name is not None)
            self.profile_box.configure(values=service.profile_names())
            self.show_profile_name()
            self.baseline = self.snapshot()
            self.status.config(text=f"Профиль «{name}» сохранён. Файл сборки — {name}.filter")
            return True
        except (OSError, ValueError) as error:
            messagebox.showerror("Профиль", str(error))

    def build(self):
        if self.busy:
            messagebox.showinfo("Сборка", "Дождитесь обновления или отмените его.")
            return
        if self.save():
            try:
                if self.prefs.get("summary", True):
                    text = service.generate(self.settings)
                    message = release.summary(self.settings, self.prices)
                    missing = service.missing_sounds(text, service.output_path(self.settings).parent)
                    if missing:
                        message += "\nНе найдены звуки · " + ", ".join(missing)
                    if not messagebox.askokcancel(
                        "Собрать фильтр?",
                        message + "\n\n" + str(service.output_path(self.settings)),
                        parent=self.root,
                    ):
                        return
                path = service.build(self.settings)
                messagebox.showinfo("Фильтр сохранён", str(path))
            except (OSError, ValueError, KeyError, TypeError) as error:
                messagebox.showerror("Ошибка сборки", str(error))


def run():
    import sys

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Skylud.PoE2.LootFilter")
    root = tk.Tk()

    def report_error(kind, error, trace):
        service.LOG.error("Ошибка интерфейса", exc_info=(kind, error, trace))
        messagebox.showerror(APP_NAME, f"{error}\\nПодробности в logs/skylud.log", parent=root)

    root.report_callback_exception = report_error
    try:
        Editor(root)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as error:
        service.LOG.exception("Ошибка запуска")
        root.withdraw()
        messagebox.showerror(
            "Ошибка запуска", f"{error}\\nПроверьте profiles и резервные копии profiles/backups."
        )
        root.destroy()
        return
    root.mainloop()
