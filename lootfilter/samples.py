"""Локальные записи сигналов. Содержимое sounds не входит в профиль или сборку."""

import re
from pathlib import Path

from . import service

NAME = re.compile(r"(?:AlertSound[_ -]?)?0?([1-9]|1[0-6])\.(mp3|wav)", re.IGNORECASE)


def inspect_samples(paths):
    """Не выбираем произвольно между двумя записями одного сигнала."""
    found = {}
    for path in paths:
        path = Path(path)
        match = NAME.fullmatch(path.name)
        if not match:
            raise ValueError(
                f"{path.name} — ожидается имя от 1 до 16, например AlertSound1.mp3 или 1.wav."
            )
        number = int(match[1])
        if number in found:
            raise ValueError(f"Для сигнала №{number} выбрано несколько файлов.")
        if not 0 < path.stat().st_size <= 16 * 1024 * 1024:
            raise ValueError(f"{path.name} — требуется непустой файл до 16 МБ.")
        import pygame

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            if pygame.mixer.Sound(str(path)).get_length() <= 0:
                raise ValueError(f"Нет звука в {path.name}")
        except pygame.error as error:
            raise ValueError(f"Не удалось проверить {path.name}: {error}") from error
        found[number] = path
    return found


def import_samples(found):
    folder = service.ROOT / "sounds"
    folder.mkdir(exist_ok=True)
    added = []
    skipped = []
    for number, source in found.items():
        target = folder / f"AlertSound{number}{source.suffix.lower()}"
        if any(
            (folder / f"{stem}.{ext}").is_file()
            for stem in (str(number), f"AlertSound{number}")
            for ext in ("mp3", "wav")
        ):
            skipped.append(number)
            continue
        data = source.read_bytes()
        with target.open("xb") as file:
            file.write(data)
        added.append(number)
    return added, skipped
