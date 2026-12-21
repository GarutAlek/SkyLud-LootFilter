"""Редактор экипировки. Изменения попадают в профиль только после нажатия «Применить»."""

import tkinter as tk
from copy import deepcopy
from tkinter import messagebox, ttk

from .endgame import (
    BASES,
    EXCEPTIONAL_QUALITY,
    FIELDS,
    FLASKS,
    RARITIES,
    SOCKET_MINIMUM,
    TOP,
    WEAPONS,
    class_minimum,
    effective_rule,
    equipment,
    level_for,
    protection,
    protection_limits,
    set_class_minimum,
)
from .icons import HoverIcon, window_icon

GROUPS = {
    "Броня": {
        "Нагрудники": "Body Armours",
        "Шлемы": "Helmets",
        "Перчатки": "Gloves",
        "Обувь": "Boots",
        "Фокусы": "Foci",
        "Баклеры": "Bucklers",
        "Башенные щиты": "Tower Shields",
        "Щиты с гербом": "Crest Shields",
        "Круглые щиты": "Targes",
    },
    "Оружие": {
        "Луки": "Bows",
        "Арбалеты": "Crossbows",
        "Кинжалы": "Daggers",
        "Жезлы": "Wands",
        "Скипетры": "Sceptres",
        "Посохи": "Staves",
        "Боевые посохи": "Quarterstaves",
        "Копья": "Spears",
        "Ловушки": "Traps",
        "Талисманы": "Talismans",
        "Одноручные мечи": "One Hand Swords",
        "Двуручные мечи": "Two Hand Swords",
        "Одноручные булавы": "One Hand Maces",
        "Двуручные булавы": "Two Hand Maces",
    },
    "Флаконы": {"Флаконы здоровья": "Life Flasks", "Флаконы маны": "Mana Flasks"},
    "Аксессуары": {
        "Кольца": "Rings",
        "Амулеты": "Amulets",
        "Пояса": "Belts",
        "Колчаны": "Quivers",
        "Самоцветы": "Jewels",
    },
}


LABELS = ("Обычные", "Магические", "Редкие")
STATS = ("Armour", "Evasion", "EnergyShield", "Damage")
ALL = "__class__"


def describe(value):
    return "Скрыть" if value is None else f"от {value}" if value else "Все"


class EquipmentEditor(tk.Toplevel):
    def __init__(self, parent, settings):
        super().__init__(parent)
        from . import themes

        palette = getattr(parent, "palette", None) or themes.apply(parent, themes.preferred())
        self.title("Базы экипировки")
        self.transient(parent)
        window_icon(self)
        self.settings = settings
        self.options = deepcopy(settings.get("equipment", {}))
        self.rules = self.options.setdefault("classes", {})
        for rule in self.rules.values():
            rule.pop("show_all_from", None)
        self.catalog = BASES
        old = set(self.options.get("hidden", []))
        for cls, bases in self.catalog.items():
            for base in old.intersection(bases):
                overrides = self.rules.setdefault(cls, {}).setdefault("bases", {})
                overrides[base] = dict.fromkeys(RARITIES)
        self.options["hidden"] = sorted(old.difference(*self.catalog.values()))
        self.names = {k: v for group in GROUPS.values() for k, v in group.items()}
        self.query = tk.StringVar()
        self.sort = "EnergyShield"
        self.reverse = True
        panel = ttk.Frame(self, padding=16)
        panel.pack(fill="both", expand=True)
        bar = ttk.Frame(panel)
        bar.pack(fill="x", pady=(0, 10))
        self.selector = ttk.Combobox(bar, state="readonly", values=list(self.names), width=23)
        self.selector.current(0)
        self.selector.pack(side="left")
        self.selector.bind("<<ComboboxSelected>>", self.change_class)
        ttk.Label(bar, text="Поиск базы").pack(side="left", padx=8)
        ttk.Entry(bar, textvariable=self.query).pack(side="left", fill="x", expand=True)
        ttk.Button(bar, text="Добавить базу", command=self.add).pack(side="left", padx=8)
        self.extra_button = ttk.Button(bar, command=self.extra)
        self.extra_button.pack(side="left")
        limits = ttk.Frame(panel)
        limits.pack(fill="x", pady=(0, 10))
        ttk.Label(limits, text="Лучших баз в группе").pack(side="left")
        self.count_box = ttk.Combobox(limits, state="readonly", width=5)
        self.count_box.pack(side="left", padx=(8, 24))
        self.count_box.bind("<<ComboboxSelected>>", self.update_limits)
        ttk.Label(limits, text="Минимальный ilvl").pack(side="left")
        self.minimum = tk.StringVar()
        self.level_entry = ttk.Entry(
            limits,
            textvariable=self.minimum,
            width=6,
            validate="key",
            validatecommand=(self.register(self.valid_level), "%P"),
        )
        self.level_entry.pack(side="left", padx=8)
        self.level_entry.bind("<Return>", self.update_limits)
        self.level_entry.bind("<FocusOut>", self.update_limits)
        ttk.Label(limits, text="для всех видимых баз класса").pack(side="left")
        ttk.Button(limits, text="Сбросить пороги", command=self.reset_limits).pack(side="right")
        self.protection = tk.StringVar(self)
        ttk.Label(
            panel,
            textvariable=self.protection,
            foreground=palette.accent,
            font=("Segoe UI", 10, "bold"),
            wraplength=800,
        ).pack(anchor="w", pady=(0, 8))
        box = ttk.Frame(panel)
        box.pack(fill="both", expand=True)
        cols = ("name", *STATS, *RARITIES)
        self.table = ttk.Treeview(box, show="headings", columns=cols, height=12)
        for key, title, size in zip(
            cols,
            ("База", "Броня", "Уклонение", "Энергощит", "Урон", *LABELS),
            (230, 65, 85, 90, 70, 90, 105, 85),
        ):
            self.table.heading(key, text=title, command=lambda k=key: self.order(k))
            self.table.column(
                key, width=size, stretch=key == "name", anchor="w" if key == "name" else "center"
            )
        self.table.tag_configure("class", background=palette.field, foreground=palette.accent)
        self.table.tag_configure("custom", background=palette.hover, foreground=palette.text)
        self.table.tag_configure("hidden", foreground=palette.muted, background=palette.bg)
        scroll = ttk.Scrollbar(box, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        self.hover = HoverIcon(
            self.table, lambda key: self.catalog[self.current].get(key, {}).get("icon")
        )
        self.table.bind("<Double-1>", self.edit_cell)
        self.table.bind("<<TreeviewSelect>>", self.summary)
        self.hint = ttk.Label(panel)
        self.hint.pack(anchor="w", pady=(6, 0))
        self.selection = ttk.Label(panel, font=("Segoe UI", 10, "bold"))
        self.selection.pack(anchor="w", pady=(12, 4))
        actions = ttk.Frame(panel)
        actions.pack(fill="x")
        self.rarity_buttons = {}
        for rarity, label, color in zip(RARITIES, LABELS, ("#ffffff", "#b9cbff", "#ffdf74")):
            button = tk.Button(
                actions,
                text=label,
                bg=palette.field,
                fg=color,
                activebackground=palette.hover,
                activeforeground=color,
                relief="flat",
                padx=16,
                pady=5,
                command=lambda r=rarity: self.edit(r),
            )
            button.pack(side="left", padx=(0, 6))
            self.rarity_buttons[rarity] = button
        self.hide_all = ttk.Button(
            actions, text="Скрыть все", command=lambda: self.set_levels(dict.fromkeys(self.rarities))
        )
        self.hide_all.pack(side="left")
        ttk.Button(actions, text="Всегда скрывать…", command=self.force_hide).pack(side="left", padx=6)
        ttk.Button(actions, text="Сбросить выбранное", command=lambda: self.set_levels({}, True)).pack(
            side="right"
        )
        footer = ttk.Frame(panel)
        footer.pack(fill="x", pady=(14, 0))
        ttk.Label(
            footer, text="«Запрет» скрывает базу даже при выполнении условий приоритетного показа."
        ).pack(side="left")
        ttk.Button(footer, text="Применить", style="Primary.TButton", command=self.apply).pack(
            side="right"
        )
        ttk.Button(footer, text="Отмена", command=self.destroy).pack(side="right", padx=4)
        self.query.trace_add("write", self.redraw)
        self.change_class()
        self.bind("<Escape>", lambda _: self.destroy())
        self.grab_set()

    @staticmethod
    def valid_level(text):
        return not text or (len(text) <= 3 and text.isdecimal() and int(text) <= 100)

    def commit_minimum(self):
        value = self.minimum.get()
        if value and int(value) != class_minimum(self.current, self.rule):
            set_class_minimum(self.rule, int(value))
        self.minimum.set(str(class_minimum(self.current, self.rule)))

    def change_class(self, *_):
        if hasattr(self, "current"):
            self.commit_minimum()
        self.current = self.names[self.selector.get()]
        self.extra_button.configure(
            text="Качество и сокеты…" if self.current in SOCKET_MINIMUM else "Качество…"
        )
        flask = self.current in FLASKS
        self.rarities = RARITIES[:2] if flask else RARITIES
        self.table.configure(displaycolumns=("name", *self.rarities) if flask else "#all")
        rare = self.rarity_buttons["Rare"]
        if flask:
            rare.pack_forget()
        elif not rare.winfo_manager():
            rare.pack(side="left", padx=(0, 6), before=self.hide_all)
        self.rule = self.rules.setdefault(self.current, {})
        self.update_protection()
        self.sort = "Damage" if self.current in WEAPONS else "EnergyShield"
        self.reverse = True
        self.sync_limits()
        self.query.set("")
        self.table.selection_set(ALL)
        self.table.yview_moveto(0)

    def sync_limits(self):
        ranked = bool(TOP.get(self.current))
        count = self.rule.get("top_count", 3)
        self.count_box.configure(
            state="readonly" if ranked else "disabled",
            values=list(range(len(self.catalog[self.current]) + 1)),
        )
        self.count_box.set(str(count) if ranked else "—")
        self.minimum.set(str(class_minimum(self.current, self.rule)))
        self.hint.config(
            text="Введите уровень от 0 до 100 и нажмите Enter. 0 снимает ограничение. Скрытые базы останутся скрыты."
        )

    def update_limits(self, event=None):
        self.commit_minimum()
        if TOP.get(self.current):
            self.rule["top_count"] = int(self.count_box.get())
        self.sync_limits()
        self.redraw()
        self.table.yview_moveto(0)

    def reset_limits(self):
        self.rule.pop("top_count", None)
        set_class_minimum(self.rule, class_minimum(self.current, {}))
        self.sync_limits()
        self.redraw()

    def order(self, key):
        self.reverse = not self.reverse if key == self.sort else key != "name"
        self.sort = key
        self.redraw()
        self.table.yview_moveto(0)

    def redraw(self, *_):
        table = self.table
        pos = table.yview()[0]
        selected = table.selection()
        table.delete(*table.get_children())
        self.hover.hide()
        # Автоматический рейтинг нужен для предпросмотра. В профиль пишем только ручные настройки.
        self.resolved = effective_rule(self.current, self.rule)
        default = [level_for(self.resolved, r) for r in RARITIES]
        # Движок уже учёл ручные пороги и настройки старых профилей.
        automatic = self.resolved.get("automatic", set())
        top_label = f"Топ-{self.rule.get('top_count', 3)}"
        labels = [
            top_label if rarity in automatic else describe(level)
            for rarity, level in zip(RARITIES, default)
        ]
        table.insert("", "end", iid=ALL, values=("Весь класс", "", "", "", "", *labels), tags=("class",))
        rows = []
        overrides = self.resolved.get("bases", {})
        catalog = self.catalog[self.current]
        query = self.query.get().strip().casefold()
        for name in sorted(catalog.keys() | overrides.keys() | self.rule.get("force_hide", {}).keys()):
            if query not in name.casefold():
                continue
            stats = [catalog.get(name, {}).get(k, 0) for k in STATS]
            custom = overrides.get(name, {})
            levels = [custom.get(rarity, level) for rarity, level in zip(RARITIES, default)]
            forced = self.rule.get("force_hide", {}).get(name, ())
            rows.append((name, *stats, *(None if r in forced else v for r, v in zip(RARITIES, levels))))
        index = table["columns"].index(self.sort)
        rows.sort(key=lambda row: row[index] if row[index] is not None else -1, reverse=self.reverse)
        # Внутри видимых и скрытых баз сохраняется сортировка по выбранному столбцу.
        if self.current in FLASKS and self.sort in STATS:
            order = {base: i for i, base in enumerate(reversed(catalog))}
            rows.sort(key=lambda row: order.get(row[0], len(order)))
        rows.sort(key=lambda row: all(v is None for v in row[5:5 + len(self.rarities)]))
        for row in rows:
            name = row[0]
            displayed = row[5:5 + len(self.rarities)]
            tag = ""
            if all(level is None for level in displayed):
                tag = "hidden"
            elif name in self.rule.get("bases", {}):
                tag = "custom"
            forced = self.rule.get("force_hide", {}).get(name, ())
            cells = ["Запрет" if r in forced else describe(v) for r, v in zip(RARITIES, displayed)]
            table.insert(
                "", "end", iid=name, tags=(tag,), values=(name, *(n or "—" for n in row[1:5]), *cells)
            )
        table.selection_set(
            [key for key in selected if table.exists(key) and not (query and key == ALL)]
        )
        table.yview_moveto(0 if query else pos)
        self.summary()

    def summary(self, *_):
        keys = self.table.selection()
        if ALL in keys:
            text = "Весь класс · " + self.selector.get()
        elif len(keys) > 1:
            text = f"Выбрано баз — {len(keys)}"
        else:
            text = keys[0] if keys else "Выберите базу"
        if len(keys) == 1 and keys[0] in self.rule.get("force_hide", {}):
            text += " · действует запрет показа"
        self.selection.config(text=text)

    def force_hide(self):
        names = self.table.selection()
        if not names or ALL in names:
            messagebox.showinfo(
                "Запрет показа", "Выберите одну или несколько баз без строки «Весь класс».", parent=self
            )
            return
        dialog = self.popup("Всегда скрывать")
        panel = ttk.Frame(dialog, padding=16)
        panel.pack()
        ttk.Label(
            panel,
            text=names[0] if len(names) == 1 else f"Выбрано баз — {len(names)}",
            style="Section.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            panel,
            text="Отмеченные редкости будут скрыты независимо от остальных настроек. "
            "Уникальные предметы не затрагиваются.",
            wraplength=380,
        ).pack(pady=8, anchor="w")
        forced = self.rule.get("force_hide", {})
        flags = {}
        for rarity, label in zip(self.rarities, LABELS):
            states = {rarity in forced.get(name, ()) for name in names}
            # Смешанное состояние сохраняет индивидуальный выбор, пока пользователь не менял флажок.
            value = int(states.pop()) if len(states) == 1 else -1
            var = tk.IntVar(dialog, value=value)
            flags[rarity] = var
            button = ttk.Checkbutton(panel, text=label, variable=var)
            button.pack(anchor="w", pady=2)
            if value == -1:
                button.state(["alternate"])

        def accept():
            rules = self.rule.setdefault("force_hide", {})
            for name in names:
                old = rules.get(name, ())
                selected = [r for r, v in flags.items() if v.get() == 1 or (v.get() == -1 and r in old)]
                if selected:
                    rules[name] = selected
                else:
                    rules.pop(name, None)
            dialog.destroy()
            self.redraw()

        def mark(value):
            for flag in flags.values():
                flag.set(value)

        bar = ttk.Frame(panel)
        bar.pack(fill="x", pady=(10, 0))
        ttk.Button(bar, text="Все", command=lambda: mark(1)).pack(side="left")
        ttk.Button(bar, text="Снять запрет", command=lambda: mark(0)).pack(side="left", padx=5)
        ttk.Button(bar, text="Применить", command=accept).pack(side="right")

    def set_levels(self, changes, reset=False):
        selected = self.table.selection()
        if ALL in selected:
            if reset:
                for key in (*RARITIES, "levels", "ItemLevel"):
                    self.rule.pop(key, None)
            else:
                self.rule.setdefault("levels", {}).update(changes)
        for name in selected:
            if name == ALL:
                continue
            bases = self.rule.setdefault("bases", {})
            if reset:
                bases.pop(name, None)
                self.rule.get("force_hide", {}).pop(name, None)
            else:
                bases.setdefault(name, {}).update(changes)
        self.redraw()

    def edit_cell(self, event):
        key = self.table.identify_row(event.y)
        col = self.table.identify_column(event.x)
        if key and col and col != "#0":
            rarity = self.table.column(col, "id")
            if rarity in self.rarities:
                self.table.selection_set(key)
                self.edit(rarity)

    def edit(self, rarity):
        keys = self.table.selection()
        if not keys:
            return
        dialog = self.popup(LABELS[RARITIES.index(rarity)])
        ttk.Label(dialog, text=self.selection["text"]).pack(pady=8, padx=16)
        if any(rarity in self.rule.get("force_hide", {}).get(k, ()) for k in keys):
            ttk.Label(dialog, text="Действует запрет. Снять его можно в «Всегда скрывать…».").pack(
                padx=12
            )
        value = (
            self.resolved.get("bases", {}).get(keys[0], {}).get(rarity, level_for(self.resolved, rarity))
        )
        ttk.Label(dialog, text="Минимальный уровень предмета").pack(padx=16)
        var = tk.StringVar(value=str(value or 0))
        field = ttk.Spinbox(dialog, textvariable=var, from_=0, to=100, width=12)
        field.pack(pady=6)
        field.focus_set()
        field.selection_range(0, "end")

        def update(mode):
            if mode == "min" and (not var.get().isdecimal() or int(var.get()) > 100):
                messagebox.showerror("Уровень", "Введите число от 0 до 100.", parent=dialog)
                return
            self.set_levels({rarity: int(var.get()) if mode == "min" else 0 if mode == "all" else None})
            dialog.destroy()

        bar = ttk.Frame(dialog, padding=12)
        bar.pack()
        for title, mode in (("Показать все", "all"), ("Скрыть", "hide"), ("Применить", "min")):
            ttk.Button(bar, text=title, command=lambda m=mode: update(m)).pack(side="left", padx=3)
        dialog.bind("<Return>", lambda _: update("min"))

    def popup(self, title):
        window = tk.Toplevel(self)
        window.title(title)
        window.transient(self)
        window_icon(window)
        window.grab_set()
        window.bind("<Escape>", lambda _: window.destroy())
        window.bind("<Destroy>", lambda event: self.grab_set() if event.widget == window else None)
        return window

    def add(self):
        from tkinter.simpledialog import askstring

        name = askstring("Добавить базу", "Английское название базы для выбранного класса", parent=self)
        if name and name.strip() and name.strip() != ALL:
            name = name.strip()
            self.rule.setdefault("bases", {}).setdefault(name, {})
            self.query.set(name)
            self.table.selection_set(name)

    def update_protection(self):
        quality, sockets = protection_limits(self.options, self.current)
        parts = []
        if quality:
            parts.append(f"качество от {quality}%")
        if sockets:
            parts.append(f"сокеты от {sockets}")
        self.protection.set("Приоритетный показ · " + (" или ".join(parts) or "отключён"))

    def extra(self):
        dialog = self.popup(self.selector.get())
        panel = ttk.Frame(dialog, padding=16)
        panel.pack()
        values = {}

        def field(key, label, value, maximum):
            row = ttk.Frame(panel)
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label).pack(side="left")
            var = tk.StringVar(dialog, value=str(value))
            values[key] = (var, maximum)
            ttk.Spinbox(row, textvariable=var, from_=0, to=maximum, width=8).pack(side="right")

        ttk.Label(panel, text="Приоритетный показ", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            panel,
            text="Достаточно одного условия. Запрет для базы действует первым. "
            "0 отключает соответствующее условие.",
            wraplength=410,
        ).pack(anchor="w", pady=6)
        field(
            "default",
            "Качество для всех классов, %",
            self.options.get("show_quality", EXCEPTIONAL_QUALITY),
            100,
        )
        field(
            "show_quality",
            "Качество этого класса, % (пусто — общее)",
            self.rule.get("show_quality", ""),
            100,
        )
        if self.current in SOCKET_MINIMUM:
            field(
                "show_sockets",
                "Сокеты этого класса",
                self.rule.get("show_sockets", SOCKET_MINIMUM[self.current]),
                6,
            )
        ttk.Separator(panel).pack(fill="x", pady=10)
        ttk.Label(panel, text="Обычные минимумы класса", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            panel,
            text="0 отключает соответствующее условие.",
            wraplength=410,
        ).pack(anchor="w", pady=6)
        for key in (("Quality", "Sockets") if self.current in SOCKET_MINIMUM else ("Quality",)):
            field(key, FIELDS[key], self.rule.get(key, 0), 9999)

        def accept():
            result = {}
            for key, (var, maximum) in values.items():
                text = var.get().strip()
                if not text and key == "show_quality":
                    continue
                if not text.isdecimal() or len(text) > 4 or int(text) > maximum:
                    messagebox.showerror(
                        "Пороги", f"Введите целое число от 0 до {maximum}.", parent=dialog
                    )
                    return
                result[key] = int(text)
            self.options["show_quality"] = result.pop("default")
            self.rule.pop("show_quality", None)
            self.rule.update(result)
            self.update_protection()
            dialog.destroy()

        ttk.Button(panel, text="Применить", command=accept).pack(pady=6)

    def apply(self):
        self.commit_minimum()
        try:
            protection(options=self.options)
            equipment(self.options)
        except ValueError as error:
            messagebox.showerror("Экипировка", str(error), parent=self)
            return
        self.settings["equipment"] = self.options
        self.destroy()
