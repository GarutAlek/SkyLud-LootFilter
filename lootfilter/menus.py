"""Дополнительные команды главного окна."""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import APP_NAME, __version__, release, service
from .icons import window_icon


def preferences():
    try:
        data = service.read(service.PROFILES / "settings.json")
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class Menus:
    def install_menus(self):
        self.prefs = preferences()
        self.changes = []
        bar = tk.Menu(self.root)
        self.root.config(menu=bar)
        profiles = tk.Menu(bar, tearoff=False)
        bar.add_cascade(label="Профили", menu=profiles)
        for label, action in (
            ("Создать новый профиль…", self.new_profile),
            ("Создать копию…", self.save_as),
            ("Переименовать…", self.rename_profile),
            ("Удалить…", self.remove_profile),
            ("Импорт JSON…", self.import_copy),
            ("Экспорт JSON…", self.export_copy),
            ("Восстановить из копии…", lambda: self.import_copy(backup=True)),
        ):
            profiles.add_command(label=label, command=action)
        bar.add_command(label="Изменения цен", command=self.show_changes)
        bar.add_command(label="Настройки", command=self.options_dialog)
        bar.add_command(
            label="О программе",
            command=lambda: messagebox.showinfo(
                APP_NAME,
                f"{APP_NAME} {__version__}\nPoE 2 Loot Filter\n\nЦены · poe.ninja\nСправочник · PoE2DB\nКод · MIT © 2026 Skylud\nЖурнал · logs/skylud.log\n\n{APP_NAME} — независимый проект, не связанный с Grinding Gear Games и не одобренный компанией.",
            ),
        )
        self.menu = bar

    def popup(self, title):
        window = tk.Toplevel(self.root)
        window.title(title)
        window.transient(self.root)
        window_icon(window)
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()
        return window

    def options_dialog(self):
        dialog = self.popup(f"Настройки {APP_NAME}")
        panel = ttk.Frame(dialog, padding=18)
        panel.pack()
        flags = {}
        for key, title in (
            ("startup", "Загружать цены при запуске"),
            ("remember", "Запоминать лигу профиля"),
            ("summary", "Показывать сводку перед сборкой"),
        ):
            flags[key] = tk.BooleanVar(dialog, value=self.prefs.get(key, True))
            ttk.Checkbutton(panel, variable=flags[key], text=title).pack(anchor="w", pady=4)
        ttk.Label(panel, text="Автообновление, мин. · 0 отключает таймер").pack(pady=(12, 3))
        minutes = ttk.Combobox(panel, values=(0, 30, 60, 120, 240), state="readonly", width=10)
        minutes.set(str(self.prefs.get("interval", 0)))
        minutes.pack(anchor="w")

        ttk.Separator(panel).pack(fill="x", pady=10)
        ttk.Label(panel, text="Образцы сигналов 1–16 · MP3 или WAV").pack(anchor="w")
        folder = tk.StringVar(panel, value=self.prefs.get("sound_folder", ""))
        ttk.Entry(panel, textvariable=folder, state="readonly", width=45).pack(fill="x", pady=5)

        from .samples import import_samples, inspect_samples
        from .style_editor import builtin_sound

        available = ttk.Label(panel)
        available.pack(anchor="w", pady=3)

        def recount(*_):
            missing = []
            for number in range(1, 17):
                try:
                    builtin_sound(number, folder.get())
                except FileNotFoundError:
                    missing.append(str(number))
            available.config(text=f"Доступно сигналов · {16 - len(missing)} из 16")

        folder.trace_add("write", recount)
        recount()

        def import_files():
            paths = filedialog.askopenfilenames(
                parent=dialog, title="Выберите образцы 1–16", filetypes=[("MP3 и WAV", "*.mp3 *.wav")]
            )
            if not paths:
                return
            try:
                found = inspect_samples(paths)
                added, skipped = import_samples(found)
            except (OSError, ValueError, ImportError) as error:
                messagebox.showerror("Импорт сигналов", str(error), parent=dialog)
                return
            finally:
                recount()
            message = f"Добавлено в sounds · {len(added)} из {len(found)}."
            if skipped:
                message += "\nУже есть · " + ", ".join(map(str, sorted(skipped)))
            if folder.get():
                message += "\nВыбранная папка имеет приоритет. Чтобы использовать только локальные записи, нажмите «Сбросить» и «Применить»."
            messagebox.showinfo("Импорт сигналов", message, parent=dialog)

        ttk.Button(panel, text="Импортировать MP3/WAV…", command=import_files).pack(fill="x", pady=5)

        def select():
            path = filedialog.askdirectory(
                parent=dialog, title="Папка с AlertSound1.mp3 … AlertSound16.mp3"
            )
            if path:
                folder.set(path)

        buttons = ttk.Frame(panel)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Выбрать папку…", command=select).pack(side="left")
        ttk.Button(buttons, text="Сбросить", command=lambda: folder.set("")).pack(side="right")
        ttk.Label(
            panel,
            text="Импорт сразу копирует файлы в sounds без замены. Имена · AlertSound1.mp3 или 1.wav. Для самой игры файлы не нужны.",
            wraplength=310,
        ).pack(anchor="w", pady=6)

        def apply():
            data = {k: v.get() for k, v in flags.items()}
            data["interval"] = int(minutes.get())
            data["sound_folder"] = folder.get()
            try:
                service.save_json(service.PROFILES / "settings.json", data)
            except OSError as error:
                messagebox.showerror("Настройки", str(error), parent=dialog)
                return
            self.prefs = data
            self.schedule_refresh()
            dialog.destroy()

        ttk.Button(panel, text="Применить", style="Primary.TButton", command=apply).pack(
            anchor="e", pady=(14, 0)
        )

    def export_copy(self):
        path = filedialog.asksaveasfilename(
            parent=self.root,
            defaultextension=".json",
            initialfile=self.settings["profile_name"] + ".json",
            filetypes=[(f"Профиль {APP_NAME}", "*.json")],
        )
        if path:
            try:
                if Path(path).resolve().is_relative_to(service.PROFILES.resolve()):
                    raise ValueError("Для экспорта выберите папку вне profiles")
                service.save_json(Path(path), release.portable(self.snapshot()))
                self.status.config(text="Профиль экспортирован без пути к игре и файлов звуков")
            except (OSError, ValueError) as error:
                messagebox.showerror("Экспорт", str(error))

    def import_copy(self, path=None, backup=False):
        if not path:
            options = {"initialdir": str(service.PROFILES / "backups")} if backup else {}
            path = filedialog.askopenfilename(
                parent=self.root, filetypes=[(f"Профиль {APP_NAME}", "*.json")], **options
            )
        if not path:
            return
        try:
            data = release.load_copy(Path(path))
            name = simpledialog.askstring("Новый профиль", "Имя нового профиля", parent=self.root)
            if not name or not self.confirm_changes():
                return
            service.save_profile(data, name.strip(), create=True)
            self.open_settings(data)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            ArithmeticError,
        ) as error:
            messagebox.showerror("Не удалось импортировать профиль", str(error))

    def named_profile(self):
        name = self.settings["profile_name"]
        if name == service.DEFAULT_NAME:
            messagebox.showinfo(
                "Профиль",
                "Базовый профиль нельзя удалить или переименовать. Используйте «Сохранить как…».",
            )
            return None
        if not service.profile_path(name).exists():
            messagebox.showinfo("Профиль", "Сначала сохраните профиль.")
            return None
        return name

    def rename_profile(self):
        old = self.named_profile()
        if not old:
            return
        name = simpledialog.askstring("Переименовать профиль", "Новое имя", parent=self.root)
        if name and name.strip() != old:
            try:
                service.backup_profile(old)
                if self.save(name.strip()):
                    service.profile_path(old).unlink()
                    self.profile_box.configure(values=service.profile_names())
            except OSError as error:
                messagebox.showerror("Профиль", str(error))

    def remove_profile(self):
        name = self.named_profile()
        if not name or not self.confirm_changes():
            return
        if not messagebox.askyesno(
            "Удаление профиля",
            f"Удалить «{name}»? Резервная копия и готовый фильтр сохранятся.",
            parent=self.root,
        ):
            return
        try:
            data = service.profile(service.DEFAULT_NAME)
            service.backup_profile(name)
            service.activate(service.DEFAULT_NAME)
            service.profile_path(name).unlink()
            self.open_settings(data)
        except (OSError, ValueError, KeyError) as error:
            messagebox.showerror("Профиль", str(error))

    def show_changes(self):
        if not self.changes:
            messagebox.showinfo(
                "Изменения цен",
                "Нет изменений для сравнения. Обновите ранее загруженные цены этой лиги.",
            )
            return
        dialog = self.popup("Изменения цен · Divine Orb")
        table = ttk.Treeview(
            dialog,
            columns=("name", "category", "old", "new", "before", "after"),
            show="headings",
            height=18,
        )
        for key, title, width in zip(
            table["columns"],
            ("Предмет", "Категория", "Было", "Стало", "Старый тир", "Новый тир"),
            (270, 150, 90, 90, 110, 110),
        ):
            table.heading(key, text=title)
            table.column(key, width=width)
        scroll = ttk.Scrollbar(dialog, command=table.yview)
        scroll.pack(side="right", fill="y")
        table.configure(yscrollcommand=scroll.set)
        table.pack(fill="both", expand=True)

        def tier(item):
            if not item[3]:
                return "Скрыт"
            return "Исключение" if item[2] == "tier_exception" else item[2].replace("tier_", "Тир ")

        def price(item):
            return "—" if item[1] is None else f"{item[1]:.6g}"

        for category, old, new in self.changes:
            table.insert(
                "", "end", values=(new[0], category, price(old), price(new), tier(old), tier(new))
            )
