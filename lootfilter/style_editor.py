"""Редактор оформления и звука отдельного тира."""

import hashlib
import shlex
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

from . import service
from .icons import window_icon

OFF = "Нет"
BUILTIN = "Встроенный"
CUSTOM = "Свой файл"
COLORS = ["Red", "Green", "Blue", "Brown", "White", "Yellow", "Cyan", "Grey", "Orange", "Pink", "Purple"]
SHAPES = [
    "Circle",
    "Diamond",
    "Hexagon",
    "Square",
    "Star",
    "Triangle",
    "Cross",
    "Moon",
    "Raindrop",
    "Kite",
    "Pentagon",
    "UpsideDownHouse",
]
SWATCHES = {"SetTextColor": "Текст", "SetBorderColor": "Рамка", "SetBackgroundColor": "Фон"}


def parse(lines):
    commands = {}
    for line in lines:
        key, *args = shlex.split(line)
        commands[key] = args
    return commands


def import_sound(path):
    if path.suffix.lower() not in (".mp3", ".wav"):
        raise ValueError("Выберите MP3 или WAV")
    data = path.read_bytes()
    if not data:
        raise ValueError("Пустой звуковой файл")
    # Один и тот же звук из разных папок достаточно скопировать один раз.
    name = "loot_" + hashlib.sha256(data).hexdigest()[:20] + path.suffix.lower()
    target = service.OUTPUT.parent / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with target.open("xb") as file:
            file.write(data)
    elif target.read_bytes() != data:
        raise ValueError("Файл с таким именем уже существует")
    return name


def builtin_sound(number, folder=None):
    """Файлы нужны только для предпрослушивания. Игра получает номер сигнала."""
    number = int(number)
    if not 1 <= number <= 16:
        raise ValueError("Номер сигнала должен быть от 1 до 16")
    paths = [service.ROOT / "sounds", service.CACHE / "sounds"]
    if folder:
        paths.insert(0, Path(folder))
    for directory in paths:
        for stem in (f"AlertSound{number}", str(number)):
            for ext in (".mp3", ".wav"):
                candidate = directory / (stem + ext)
                if candidate.is_file():
                    return candidate
    raise FileNotFoundError(
        f"Нет образца №{number}. В настройках импортируйте AlertSound{number}.mp3 или {number}.wav либо выберите папку с образцами. В игре сигнал работает без образца."
    )


class StyleEditor(tk.Toplevel):
    def __init__(self, parent, title, sample, tier, default):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        window_icon(self)
        self.music = None
        self.timer = None
        self.tier = tier
        self.sample = sample
        self.default = default
        self.source = None
        self.swatches = {}
        self.body = ttk.Frame(self, padding=16)
        self.body.pack(fill="both", expand=True)
        self.preview = tk.Canvas(
            self.body,
            width=500,
            height=94,
            bg=parent.palette.panel if hasattr(parent, "palette") else "#19212b",
            highlightthickness=0,
        )
        self.preview.pack(fill="x", pady=(0, 8))
        self.form = ttk.Frame(self.body)
        self.form.pack(fill="x")
        footer = ttk.Frame(self.body)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(footer, text="Сбросить", command=lambda: self.load(default)).pack(side="left")
        ttk.Button(footer, text="Применить", style="Primary.TButton", command=self.apply).pack(
            side="right"
        )
        ttk.Button(footer, text="Отмена", command=self.destroy).pack(side="right", padx=6)
        self.bind("<Escape>", lambda _: self.destroy())
        self.load(tier.get("design", default))
        self.grab_set()

    def row(self, title):
        line = ttk.Frame(self.form)
        line.pack(fill="x", pady=3)
        ttk.Label(line, text=title, width=19).pack(side="left")
        return line

    def choice(self, row, options, value, width=12):
        box = ttk.Combobox(row, state="readonly", values=options, width=width)
        box.set(value)
        box.pack(side="left", padx=(0, 6))
        return box

    def destroy(self):
        self.stop_sound()
        super().destroy()

    def load(self, lines):
        self.stop_sound()
        for widget in self.form.winfo_children():
            widget.destroy()
        self.source = None
        cmds = parse(lines)
        self.size = tk.IntVar(value=int(cmds.get("SetFontSize", ["35"])[0]))
        tk.Scale(
            self.row("Размер текста"),
            variable=self.size,
            from_=1,
            to=45,
            orient="horizontal",
            length=300,
            command=self.paint,
        ).pack(side="left")
        for key, title in SWATCHES.items():
            row = self.row(title)
            values = list(map(int, cmds.get(key, [])))
            color = "#" + bytes(values[:3]).hex() if values else None
            alpha = values[3] if len(values) > 3 else 255
            button = tk.Button(row, width=12, command=lambda k=key: self.pick(k))
            button.pack(side="left")
            ttk.Button(row, text="По умолчанию", command=lambda k=key: self.set_color(k, None)).pack(
                side="left", padx=6
            )
            self.swatches[key] = (button, color, alpha)
        self.beam = self.choice(self.row("Луч"), [OFF, *COLORS], cmds.get("PlayEffect", [OFF])[0])
        row = self.row("Мини-карта")
        size, color, shape = cmds.get("MinimapIcon", ["1", "Yellow", OFF])
        self.shape = self.choice(row, [OFF, *SHAPES], shape, 16)
        self.icon = self.choice(row, COLORS, color, 9)
        self.scale = self.choice(row, ["0", "1", "2"], size, 3)
        ttk.Separator(self.form).pack(fill="x", pady=8)
        row = self.row("Сигнал фильтра")
        custom = cmds.get("CustomAlertSound") or cmds.get("CustomAlertSoundOptional")
        native = cmds.get("PlayAlertSound")
        mode = CUSTOM if custom else BUILTIN if native else OFF
        self.mode = self.choice(row, [OFF, BUILTIN, CUSTOM], mode, 16)
        self.number = self.choice(row, list(range(1, 17)), native[0] if native else "1", 5)
        self.mode.bind("<<ComboboxSelected>>", self.audio_state)
        self.number.bind("<<ComboboxSelected>>", self.audio_state)
        self.listen = ttk.Button(row, text="▶ Слушать", width=13, command=self.play_sound)
        self.listen.pack(side="left")
        row = self.row("Свой звук")
        ttk.Button(row, text="Выбрать…", command=self.browse).pack(side="left")
        self.filename = custom[0] if custom else ""
        self.file_label = ttk.Label(row, text=self.filename, width=31)
        self.file_label.pack(side="left", padx=6)
        sound = custom or native or []
        self.volume = tk.IntVar(value=int(sound[1]) if len(sound) > 1 else 100)
        self.slider = tk.Scale(
            self.row("Громкость сигнала"),
            variable=self.volume,
            from_=0,
            to=300,
            command=self.adjust_volume,
            orient="horizontal",
            length=300,
        )
        self.slider.pack(side="left")
        self.drop = tk.BooleanVar(value="DisableDropSound" not in cmds)
        ttk.Checkbutton(self.form, text="Обычный звук падения предмета", variable=self.drop).pack(
            anchor="w", pady=4
        )
        ttk.Label(
            self.form, text="При сборке свой звук копируется в выбранную папку фильтра.", wraplength=480
        ).pack(anchor="w")
        self.audio_state()
        self.paint()

    def audio_state(self, event=None):
        self.stop_sound()
        enabled = self.mode.get() == BUILTIN or (
            self.mode.get() == CUSTOM and (self.source or self.filename)
        )
        self.listen.configure(state="normal" if enabled else "disabled")
        self.number.configure(state="readonly" if self.mode.get() == BUILTIN else "disabled")
        self.slider.configure(state="disabled" if self.mode.get() == OFF else "normal")

    def adjust_volume(self, *_):
        if self.music is not None:
            self.music.set_volume(self.volume.get() / 300)

    def stop_sound(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        if self.music is not None:
            self.music.stop()
            self.music.unload()
            self.music = None
        if hasattr(self, "listen"):
            self.listen.configure(text="▶ Слушать")

    def play_sound(self):
        if self.timer is not None:
            self.stop_sound()
            return
        if self.mode.get() == BUILTIN:
            from .menus import preferences

            try:
                path = builtin_sound(self.number.get(), preferences().get("sound_folder"))
            except (OSError, ValueError) as error:
                messagebox.showinfo("Предпрослушивание", str(error), parent=self)
                return
            self.start_sound(path)
        elif self.mode.get() == CUSTOM:
            self.start_sound(self.source or service.OUTPUT.parent / self.filename)

    def start_sound(self, path):
        try:
            import pygame
        except ImportError:
            self.stop_sound()
            messagebox.showerror("Звук", "Для прослушивания установите pygame-ce.", parent=self)
            return
        try:
            pygame.mixer.init()
            pygame.mixer.music.load(str(path))
            self.music = pygame.mixer.music
            self.adjust_volume()
            self.music.play()
        except (OSError, pygame.error) as error:
            self.stop_sound()
            messagebox.showerror("Звук", f"Не удалось воспроизвести {path.name}. {error}", parent=self)
            return
        self.listen.configure(text="■ Стоп")
        self.check_sound()

    def check_sound(self):
        self.timer = None
        if self.music.get_busy():
            self.timer = self.after(80, self.check_sound)
        else:
            self.stop_sound()

    def browse(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Аудио", "*.mp3 *.wav")])
        if path:
            self.source = Path(path)
            self.file_label.configure(text=self.source.name)
            self.mode.set(CUSTOM)
            self.audio_state()

    def set_color(self, key, color):
        button, _, alpha = self.swatches[key]
        self.swatches[key] = button, color, alpha
        self.paint()

    def pick(self, key):
        color = colorchooser.askcolor(self.swatches[key][1] or "#ffffff", parent=self)[1]
        if color:
            self.set_color(key, color)

    def paint(self, *_):
        for button, color, _ in self.swatches.values():
            bg = color or "#e7e7e7"
            r, g, b = bytes.fromhex(bg[1:])
            button.config(
                text=color or "Авто",
                bg=bg,
                fg="black" if 299 * r + 587 * g + 114 * b > 140000 else "white",
            )
        text, border, background = [v[1] for v in self.swatches.values()]
        canvas = self.preview
        canvas.delete("all")
        label = self.sample if len(self.sample) <= 24 else self.sample[:21] + "…"
        item = canvas.create_text(
            250,
            47,
            text=label,
            fill=text or "#eee5d3",
            font=("Georgia", -max(5, int(self.size.get() * 0.72))),
        )
        x, y, w, h = canvas.bbox(item)
        box = canvas.create_rectangle(
            x - 10, y - 5, w + 10, h + 5, fill=background or "#080808", outline=border or "", width=2
        )
        canvas.tag_lower(box)

    def apply(self):
        lines = [f"SetFontSize {self.size.get()}"]
        for key, (_, color, alpha) in self.swatches.items():
            if color:
                r, g, b = bytes.fromhex(color[1:])
                lines.append(f"{key} {r} {g} {b} {alpha}")
        if self.beam.get() != OFF:
            lines.append(f"PlayEffect {self.beam.get()}")
        if self.shape.get() != OFF:
            lines.append(f"MinimapIcon {self.scale.get()} {self.icon.get()} {self.shape.get()}")
        volume = self.volume.get()
        if self.mode.get() == BUILTIN:
            lines.append(f"PlayAlertSound {self.number.get()} {volume}")
        elif self.mode.get() == CUSTOM:
            try:
                name = import_sound(self.source) if self.source else self.filename
                if not name:
                    raise ValueError("Выберите звуковой файл")
            except (OSError, ValueError) as error:
                messagebox.showerror("Звук", str(error), parent=self)
                return
            lines.append(f'CustomAlertSoundOptional "{name}" {volume}')
        if not self.drop.get():
            lines.append("DisableDropSound")
        self.tier["design"] = lines
        self.destroy()
