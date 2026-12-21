import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

# При запуске из IDE и консоли байткод приложения хранится вместе с остальным кэшем.
if __name__ == "__main__" and not getattr(sys, "frozen", False):
    sys.pycache_prefix = str(Path(__file__).resolve().parent / "cache" / "python")

from lootfilter import APP_NAME, __version__, service


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", default="gui", choices=["gui", "refresh", "build"])
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--self-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    command = args.command
    folder = service.ROOT / "logs"
    try:
        folder.mkdir(exist_ok=True)
        handler = RotatingFileHandler(
            folder / "skylud.log", maxBytes=512_000, backupCount=3, encoding="utf8"
        )
    except OSError:
        if command == "gui" and not args.self_test:
            from tkinter import messagebox

            messagebox.showerror(
                APP_NAME, f"Нужна запись в папку приложения. Перенесите {APP_NAME} в доступный каталог."
            )
            return
        raise
    logging.basicConfig(
        level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s"
    )
    service.LOG.info("%s %s · %s", APP_NAME, __version__, command)
    if args.self_test:
        import tkinter as tk

        import pygame

        from lootfilter.engine import render
        from lootfilter.gui import Editor
        from lootfilter.profile_wizard import (
            ProfileWizard,
            configure_profile,
            defaults,
            fresh_settings,
        )

        root = tk.Tk()
        root.withdraw()
        editor = Editor(root, offline=True)
        if (
            not pygame.version.ver
            or not editor.groups
            or not service.read(Path(service.__file__).with_name("categories.json"))
        ):
            raise RuntimeError("Не удалось загрузить ресурсы")
        wizard = ProfileWizard(editor, first=True)
        wizard.withdraw()
        root.update_idletasks()
        wizard.destroy()
        template = fresh_settings()
        profile = configure_profile(None, True, True, defaults(template), {})
        prices = {key: {} for key in profile["categories"]}
        prices["Currency"]["exalted"] = {"name": "Exalted Orb", "price": 0.01}
        text = render(profile, prices)
        service.validate_filter(text)
        if profile != template or '"Exalted Orb"' not in text or '"Ultimate Life Flask"' not in text:
            raise RuntimeError("Ошибка проверки стандартного профиля")
        root.destroy()
        (folder / "self-test.ok").write_text(__version__, encoding="utf8")
        return
    service.migrate_profiles()
    if command == "refresh":
        service.refresh()
    elif command == "build":
        print(service.build(service.profile()))
    else:
        from lootfilter.gui import run

        run()


if __name__ == "__main__":
    main()
