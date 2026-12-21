"""Первый запуск и создание профиля из поставляемых настроек."""

import tkinter as tk
from copy import deepcopy
from tkinter import messagebox, ttk

from . import endgame, service
from .engine import parse_minimum, thresholds, tier_keys, upgrade_profile
from .icons import window_icon
from .style_editor import StyleEditor, parse

MAX_TOP_COUNT = max(
    len(endgame.BASES[name]) for name, top in endgame.TOP.items() if top
)


def fresh_settings():
    return upgrade_profile(service.read(service.DEFAULT))


def defaults(settings):
    group = settings["categories"]["Currency"]
    return [group["tiers"][k]["minimum"] for k in tier_keys(group)]


def configure_profile(
    level, magic, rare, prices, currency, *, normal=True, top_count=3, designs=None
):
    settings = fresh_settings()
    if level is not None and not 0 <= level <= 100:
        raise ValueError("Уровень предмета должен быть от 0 до 100.")
    if type(top_count) is not int or not 0 <= top_count <= MAX_TOP_COUNT:
        raise ValueError(f"Количество лучших баз должно быть от 0 до {MAX_TOP_COUNT}.")
    rules = settings["equipment"]["classes"]
    for name in (*endgame.CLASSES, "Jewels", *endgame.FLASKS):
        rule = rules.get(name, {})
        if top_count != 3 and endgame.TOP.get(name):
            rule["top_count"] = min(top_count, len(endgame.BASES[name]))
        if level is not None:
            endgame.set_class_minimum(rule, level)
        for rarity, visible in (("Normal", normal), ("Magic", magic), ("Rare", rare)):
            if visible or (name in endgame.FLASKS and rarity == "Rare"):
                continue
            rule.setdefault("levels", {})[rarity] = None
            # Явное разрешение базы (например Ultimate) сильнее правила класса.
            for values in rule.get("bases", {}).values():
                values.pop(rarity, None)
        if rule:
            rules[name] = rule

    if not prices:
        raise ValueError("Оставьте хотя бы один тир.")
    normalized = []
    previous = {}
    for i, text in enumerate(prices, 1):
        try:
            amount, unit = parse_minimum(text)
        except ValueError as error:
            raise ValueError(f"T{i} — {error}") from error
        if (unit in previous and amount >= previous[unit]) or (
            not amount and i < len(prices)
        ):
            raise ValueError(
                f"T{i} — цены должны убывать, ноль допустим только в конце."
            )
        previous[unit] = amount
        normalized.append(f"{amount} {unit}")
    if designs is not None and len(designs) != len(prices):
        raise ValueError("Проверьте число стилей тиров.")
    if normalized == defaults(settings):
        if designs:
            for group in settings["categories"].values():
                for key, design in zip(tier_keys(group), designs):
                    if design is not None:
                        group["tiers"][key]["design"] = list(design)
        return settings

    for group in settings["categories"].values():
        tiers = group["tiers"]
        keys = tier_keys(group)
        new = {}
        for i, minimum in enumerate(normalized):
            rule = deepcopy(tiers[keys[min(i, len(keys) - 1)]])
            rule["minimum"] = minimum
            if designs and designs[i] is not None:
                rule["design"] = list(designs[i])
            new[f"tier_{i + 1}"] = rule
        for key in ("tier_Hide", "tier_exception"):
            new[key] = tiers[key]
        group.update(tiers=new, custom_tiers=True)
    if all(u == "divine" or currency.get(u, {}).get("price") for u in previous):
        thresholds(settings["categories"]["Currency"], currency)
    return settings


class ProfileWizard(tk.Toplevel):
    def __init__(self, editor, first=False):
        super().__init__(editor.root)
        self.editor = editor
        self.first = first
        self.title("Первый профиль" if first else "Создать новый профиль")
        self.transient(editor.root)
        window_icon(self)
        self.resizable(False, False)
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        self.name = tk.StringVar(
            self, value=service.DEFAULT_NAME if first else self.available_name()
        )
        self.level = tk.StringVar(self)
        self.top_count = tk.StringVar(self, "3")
        self.normal = tk.BooleanVar(self, True)
        self.magic = tk.BooleanVar(self, True)
        self.rare = tk.BooleanVar(self, True)
        self.rows = []
        template = fresh_settings()
        self.standard = defaults(template)
        group = template["categories"]["Currency"]
        self.styles = [
            template["styles"][group["tiers"][key]["style"]][1:]
            for key in tier_keys(group)
        ]

        top = ttk.Frame(body)
        top.pack(fill="x")
        ttk.Label(top, text="Имя профиля", style="Section.TLabel").pack(side="left")
        name = ttk.Entry(top, textvariable=self.name, width=32)
        name.pack(side="right", padx=4)
        name.selection_range(0, "end")
        name.focus_set()
        ttk.Label(body, text="Какие предметы показывать?", style="Section.TLabel").pack(
            anchor="w", pady=(14, 5)
        )
        line = ttk.Frame(body)
        line.pack(fill="x")
        ttk.Label(line, text="Уровень предмета от").pack(side="left")
        ttk.Entry(line, textvariable=self.level, width=5).pack(side="left", padx=8)
        ttk.Label(line, text="0–100 · пусто — по классу", style="Muted.TLabel").pack(
            side="left"
        )
        ranking = ttk.Frame(body)
        ranking.pack(fill="x", pady=(6, 0))
        ttk.Label(ranking, text="Лучших баз на группу").pack(side="left")
        ttk.Spinbox(
            ranking, from_=0, to=MAX_TOP_COUNT, width=5, textvariable=self.top_count
        ).pack(side="left", padx=8)
        ttk.Label(ranking, text="0 — не отбирать базы", style="Muted.TLabel").pack(
            side="left"
        )
        flags = ttk.Frame(body)
        flags.pack(fill="x", pady=4)
        ttk.Checkbutton(flags, text="Обычные (белые)", variable=self.normal).pack(
            side="left", padx=(0, 16)
        )
        ttk.Checkbutton(flags, text="Магические", variable=self.magic).pack(side="left")
        ttk.Checkbutton(flags, text="Редкие", variable=self.rare).pack(
            side="left", padx=16
        )
        ttk.Label(
            body,
            text="Экипировка и самоцветы сохраняют приоритет качества и сокетов.\n"
            "Флаконы — только Ultimate. Уникальные предметы настраиваются отдельно.",
            style="Muted.TLabel",
        ).pack(anchor="w")

        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=(12, 4))
        self.count = ttk.Label(bar, style="Section.TLabel")
        self.count.pack(side="left")
        ttk.Button(bar, text="+ Тир", command=self.add).pack(side="right")
        self.remove = ttk.Button(bar, text="− Тир", command=self.drop)
        self.remove.pack(side="right", padx=4)
        ttk.Label(body, text="Минимальные цены от дорогих к дешёвым").pack(anchor="w")
        box = ttk.Frame(body)
        box.pack(fill="x", pady=4)
        self.canvas = tk.Canvas(
            box,
            height=120,
            width=460,
            highlightthickness=0,
            bg=ttk.Style(self).lookup("TFrame", "background"),
        )
        scroll = ttk.Scrollbar(box, command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.grid_rows = ttk.Frame(self.canvas)
        self.canvas.create_window(0, 0, window=self.grid_rows, anchor="nw")
        self.grid_rows.bind(
            "<Configure>",
            lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        for value in self.standard:
            self.add(value)
        self.canvas.yview_moveto(0)
        ttk.Label(
            body,
            text="Цены и стили применяются ко всем категориям. После создания профиля\n"
            "их можно изменить отдельно для каждой категории.",
            style="Muted.TLabel",
        ).pack(anchor="w")
        ttk.Separator(body).pack(fill="x", pady=10)
        footer = ttk.Frame(body)
        footer.pack(fill="x")
        ttk.Button(
            footer, text="Создать профиль", style="Primary.TButton", command=self.accept
        ).pack(side="right")
        ttk.Button(
            footer, text="Пропустить" if first else "Отмена", command=self.destroy
        ).pack(side="right", padx=6)
        self.bind("<Escape>", lambda _: self.destroy())
        self.grab_set()

    @staticmethod
    def available_name():
        names = {name.casefold() for name in service.profile_names()}
        n = 1
        while f"профиль {n}" in names:
            n += 1
        return f"Профиль {n}"

    def add(self, value=None):
        if value is None:
            value = "0 exalted"
            if self.rows:
                _, number, unit, _ = self.rows[-1]
                try:
                    amount, code = parse_minimum(f"{number.get()} {unit.get()}")
                    if not amount:
                        raise ValueError(
                            "Сначала увеличьте нулевой порог последнего тира."
                        )
                    value = f"{amount / 2} {code}"
                except ValueError as error:
                    messagebox.showerror("Новый тир", str(error), parent=self)
                    return
        amount, code = value.split()
        row = ttk.Frame(self.grid_rows)
        row.pack(anchor="w", pady=2)
        number = tk.StringVar(self, amount)
        unit = tk.StringVar(self, code)
        index = len(self.rows)
        default = self.styles[min(index, len(self.styles) - 1)]
        tier = {}
        if index >= len(self.styles) and "design" in self.rows[-1][3]:
            tier["design"] = list(self.rows[-1][3]["design"])
        sample = tk.Canvas(row, width=58, height=28, highlightthickness=0)
        sample.pack(side="left")

        def preview():
            commands = parse(tier.get("design", default))

            def color(key, fallback):
                return (
                    "#" + bytes(map(int, commands[key][:3])).hex()
                    if key in commands
                    else fallback
                )

            sample.delete("all")
            sample.configure(bg=color("SetBackgroundColor", "#19212b"))
            sample.create_rectangle(
                1, 1, 57, 27, outline=color("SetBorderColor", ""), width=2
            )
            size = int(commands.get("SetFontSize", [35])[0])
            sample.create_text(
                29,
                14,
                text=f"T{index + 1}",
                fill=color("SetTextColor", "#ffffff"),
                font=("Georgia", -max(10, int(size * 0.43))),
            )

        def edit_style():
            dialog = StyleEditor(
                self, f"Новый профиль · T{index + 1}", "Divine Orb", tier, default
            )
            self.wait_window(dialog)
            self.grab_set()
            preview()

        preview()
        ttk.Entry(row, textvariable=number, width=14).pack(side="left", padx=5)
        ttk.Combobox(
            row,
            textvariable=unit,
            state="readonly",
            width=14,
            values=("divine", "exalted", "chaos"),
        ).pack(side="left")
        ttk.Button(row, text="Стиль…", width=9, command=edit_style).pack(
            side="left", padx=6
        )
        self.rows.append((row, number, unit, tier))
        self.refresh_count()
        self.grid_rows.update_idletasks()
        self.canvas.yview_moveto(1)

    def drop(self):
        if len(self.rows) > 1:
            self.rows.pop()[0].destroy()
            self.refresh_count()

    def refresh_count(self):
        self.count.configure(text=f"Ценовые тиры · {len(self.rows)}")
        self.remove.configure(state="normal" if len(self.rows) > 1 else "disabled")

    def accept(self):
        try:
            name = service.validate_name(self.name.get().strip())
            text = self.level.get().strip()
            if text and (not text.isdecimal() or len(text) > 3):
                raise ValueError(
                    "Введите целый уровень от 0 до 100 или оставьте поле пустым."
                )
            count = self.top_count.get().strip()
            if not count.isdecimal() or len(count) > len(str(MAX_TOP_COUNT)):
                raise ValueError(f"Введите число лучших баз от 0 до {MAX_TOP_COUNT}.")
            settings = configure_profile(
                int(text) if text else None,
                self.magic.get(),
                self.rare.get(),
                [
                    f"{number.get().strip()} {unit.get()}"
                    for _, number, unit, _ in self.rows
                ],
                self.editor.prices.get("Currency", {}),
                normal=self.normal.get(),
                top_count=int(count),
                designs=[tier.get("design") for _, _, _, tier in self.rows]
                if any("design" in tier for _, _, _, tier in self.rows)
                else None,
            )
            if self.editor.league.get() in self.editor.leagues:
                settings["league"] = self.editor.leagues[self.editor.league.get()]
            first_default = (
                self.first
                and name == service.DEFAULT_NAME
                and not service.has_profiles()
            )
            service.save_profile(settings, name, create=not first_default)
        except (ValueError, OSError) as error:
            messagebox.showerror("Создание профиля", str(error), parent=self)
            return
        self.destroy()
        self.editor.open_settings(settings)
