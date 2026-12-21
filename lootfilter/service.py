"""Работа с профилями, локальным кэшем и экспортом фильтров."""

import json
import logging
import re
import sys
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event

from .engine import render, upgrade_profile
from .prices import API, ENDPOINTS, economy_json, fetch_prices, parse_prices

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else RESOURCES.parent
LOG = logging.getLogger("skylud")
LOG.addHandler(logging.NullHandler())
CACHE = ROOT / "cache"
CACHE_DIR = CACHE / "prices"
DEFAULT = RESOURCES / "default.json"
PROFILES = ROOT / "profiles"
USER = PROFILES / "user.json"
OUTPUT = ROOT / "output/my_filter.filter"


def migrate_profiles():
    """Переносим настройки старых версий до чтения темы и активного профиля."""
    legacy = CACHE / "profiles"
    if not legacy.is_dir():
        return
    if not PROFILES.exists():
        legacy.rename(PROFILES)
        return

    # При обновлении поверх другой установки сохраняем обе версии совпадающих файлов.
    for folder in (Path("."), Path("named")):
        for source in (legacy / folder).glob("*.json"):
            target = PROFILES / folder / source.name
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
    backup = PROFILES / "legacy"
    index = 1
    while backup.exists():
        index += 1
        backup = PROFILES / f"legacy-{index}"
    legacy.rename(backup)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


DEFAULT_NAME = "my_filter"


def validate_name(name):
    # Имя профиля используется и как имя файла в Windows.
    if (
        not name
        or name != name.strip()
        or name.endswith(".")
        or len(name) > 100
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        or re.match(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\.|$)", name, re.IGNORECASE)
    ):
        raise ValueError("Введите допустимое имя файла Windows длиной до 100 символов.")
    if name.lower().endswith((".filter", ".json")):
        raise ValueError("Введите название без расширения .filter или .json")
    return name


def profile_names():
    folder = USER.parent / "named"
    names = sorted((p.stem for p in folder.glob("*.json") if p.is_file()), key=str.casefold)
    return [DEFAULT_NAME, *names]


def has_profiles():
    # my_filter присутствует в списке даже до первого сохранения.
    return USER.is_file() or len(profile_names()) > 1


def active_name():
    try:
        name = read(USER.parent / "active.json")
    except (OSError, ValueError):
        return DEFAULT_NAME
    return name if name in profile_names() else DEFAULT_NAME


def activate(name):
    save_json(USER.parent / "active.json", validate_name(name))


def profile_path(name):
    # Старые настройки по-прежнему доступны под именем my_filter.
    if validate_name(name) == DEFAULT_NAME:
        return USER
    return USER.parent / "named" / f"{name}.json"


def profile(name=None):
    name = active_name() if name is None else name
    path = profile_path(name)
    if name == DEFAULT_NAME and not path.exists():
        path = DEFAULT
    settings = upgrade_profile(read(path))
    settings["profile_name"] = name
    return settings


def backup_profile(name):
    """Сохраняем предыдущую версию перед заменой. Восстановление открывает копию."""
    path = profile_path(name)
    folder = USER.parent / "backups" / name
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
    save(folder / f"{stamp}.json", path.read_text(encoding="utf8"))
    for older in sorted(folder.glob("????-??-??_??-??-??_??????.json"))[:-10]:
        older.unlink()


def save_profile(settings, name, *, create=False):
    path = profile_path(name)
    if create and name.casefold() in {n.casefold() for n in profile_names()}:
        raise ValueError("Такой профиль уже есть. Выберите другое имя.")
    data = {**settings, "profile_name": name}
    if path.exists() and read(path) != data:
        backup_profile(name)
    save_json(path, data)
    activate(name)
    settings["profile_name"] = name


def save(path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    # Сначала записываем файл целиком. Если запись сорвётся, старый профиль останется на месте.
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        tmp = Path(f.name)
        f.write(text)
    tmp.replace(path)


def save_json(path, data):
    save(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def cache(league):
    if not league.isalnum():
        raise ValueError("Недопустимый код лиги")
    return CACHE_DIR / f"prices_{league}.json"


def supported_leagues(entries):
    return {
        name: slug
        for name, slug in entries.items()
        if slug.casefold() not in ("earlyaccess", "earlyaccesshc", "hcearlyaccess")
    }


def leagues():
    index = CACHE_DIR / "leagues.json"
    if not index.exists():
        return {}
    try:
        return supported_leagues(read(index))
    except (ValueError, AttributeError, TypeError):
        LOG.warning("Повреждён список лиг, требуется обновление")
        return {}


def sync_leagues(entries, *, check_prices=False, ids=None):
    if not entries or not all(
        isinstance(x.get("name"), str)
        and x["name"].strip()
        and isinstance(x.get("url"), str)
        and x["url"].isalnum()
        for x in entries
    ):
        raise ValueError("Некорректный список лиг")

    # Первую лигу открываем при запуске. Внутри группы сохраняем порядок poe.ninja.
    def priority(item):
        if item.get("hardcore") or item.get("isPrivate"):
            return 3
        if item["url"] in ("standard", "hardcore"):
            return 2
        return 0 if item.get("indexed") else 1

    current = {x["name"]: x["url"] for x in sorted(entries, key=priority)}
    # Скрытые лиги могут вернуться с новыми ценами. Чистим кэш только для исчезнувших из API.
    active = set(current.values())
    if len(active) != len(entries) or len(current) != len(entries):
        raise ValueError("Повторяющиеся лиги в ответе poe.ninja")
    current = supported_leagues(current)
    if check_prices:
        previous = set(leagues().values())
        with ThreadPoolExecutor(max_workers=3) as pool:
            identifiers = [(ids or {}).get(slug, name) for name, slug in current.items()]
            available = pool.map(has_currency_prices, identifiers)
            current = {
                name: slug
                for (name, slug), ok in zip(current.items(), available)
                if ok or (ok is None and slug in previous)
            }
    if not current:
        raise ValueError("Нет доступных цен. Сохранён предыдущий список лиг.")
    if ids:
        save_json(CACHE_DIR / "league_ids.json", ids)
    save_json(CACHE_DIR / "leagues.json", current)
    for path in CACHE_DIR.glob("prices_*.json"):
        slug = path.stem.removeprefix("prices_")
        if slug.isalnum() and slug not in active and path.is_file():
            path.unlink()
    return current


def has_currency_prices(name):
    """Проверяем обязательную для расчёта тиров категорию Currency."""
    import requests

    try:
        data = economy_json(
            requests, ENDPOINTS["exchange"], {"league": name, "type": "Currency"}, timeout=8
        )
        if not data["lines"]:
            return False
        core = data["core"]
        if core.get("primary", "divine") != "divine" and not core.get("rates", {}).get("divine"):
            return False
        return any(item.get("price") is not None for item in parse_prices(data).values())
    except (requests.RequestException, KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
        # При сбое сохраняем прежнюю видимость лиги.
        return None


def update_leagues():
    import requests

    data = economy_json(requests, f"{API}/leagues", timeout=12)
    if not isinstance(data, list) or not data:
        raise ValueError("Не удалось получить лиги poe.ninja")
    entries = []
    ids = {}
    for league in data:
        identifier = league["id"]
        label = league["name"]
        # Сохраняем старые ключи кеша и профилей для HC-лиг.
        slug = "".join(ch for ch in identifier.casefold() if ch.isalnum())
        if slug == "hcearlyaccess":
            slug = "earlyaccesshc"
        elif identifier.lower().startswith("hc "):
            slug = slug[2:] + "hc"
        ids[slug] = identifier
        entries.append(
            {"name": label, "url": slug, "hardcore": label.startswith("HC ") or slug == "hardcore"}
        )
    return sync_leagues(entries, check_prices=True, ids=ids)


def selected_league(settings, available):
    if not available:
        raise ValueError("Обновите список лиг")
    slug = settings.get("league")
    return slug if slug in available.values() else next(iter(available.values()))


def prices_for(league):
    path = cache(league)
    if not path.exists():
        return {}
    try:
        data = read(path)
        if isinstance(data, dict):
            return {
                k: rows
                for k, rows in data.items()
                if isinstance(rows, dict)
                and all(
                    isinstance(item, dict)
                    and isinstance(item.get("name"), str)
                    and (item.get("price") is None or isinstance(item["price"], (float, int)))
                    for item in rows.values()
                )
            }
    except ValueError:
        LOG.warning("Повреждён кэш цен для %s", league)
    return {}


@dataclass
class Update:
    prices: dict
    failed: list[str]
    updated: list[str]


def timestamps(league):
    path = cache(league).with_suffix(".times.json")
    try:
        data = read(path)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def refresh_prices(league, category=None, *, categories=None, progress=None, cancel=None):
    """Собираем обновление в памяти. Отмена до записи не меняет цены на диске."""
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    available = leagues()
    name = next((name for name, slug in available.items() if slug == league), None)
    if not name:
        raise ValueError("Сначала обновите список лиг")
    types = read(Path(__file__).with_name("categories.json"))
    prices = prices_for(league)
    keys = [category] if category else list(categories or profile()["categories"])
    times = timestamps(league)
    updated, failed = [], []
    cancel = cancel or Event()
    with requests.Session() as session:
        retry = Retry(total=1, status_forcelist=(502, 503, 504), respect_retry_after_header=False)
        session.mount("https://", HTTPAdapter(max_retries=retry))
        try:
            name = read(CACHE_DIR / "league_ids.json").get(league, name)
        except (OSError, ValueError, AttributeError):
            pass
        for index, key in enumerate(keys, 1):
            if cancel.is_set():
                raise CancelledError
            if progress:
                progress(index, len(keys), key)
            try:
                items = fetch_prices(session, name, types[key])
                if not items or not all(item.get("name") for item in items.values()):
                    raise ValueError("Нет данных")
                if key == "Currency" and not any(
                    item.get("price") is not None for item in items.values()
                ):
                    raise ValueError("Валюта без курсов")
            except (OSError, KeyError, TypeError, ValueError, ArithmeticError, AttributeError) as error:
                LOG.warning("Обновление %s / %s: %s", league, key, type(error).__name__)
                failed.append(key)
                continue
            prices[key] = items
            times[key] = datetime.now().isoformat(timespec="seconds")
            updated.append(key)
    if cancel.is_set():
        raise CancelledError
    if updated:
        save_json(cache(league), prices)
        save_json(cache(league).with_suffix(".times.json"), times)
    return Update(prices, failed, updated)


def refresh(league=None, category=None):
    settings = profile()
    if not league:
        league = selected_league(settings, update_leagues())
    result = refresh_prices(league, category, categories=settings["categories"])
    if result.failed:
        raise ValueError("Не обновлены категории: " + ", ".join(result.failed))
    return result.prices


def generate(settings):
    prices = prices_for(selected_league(settings, leagues()))
    missing = [key for key in settings["categories"] if not prices.get(key)]
    if missing:
        raise ValueError("Обновите категории: " + ", ".join(missing))
    text = render(settings, prices)
    validate_filter(text)
    return text


def validate_filter(text):
    """Базовая проверка структуры. Синтаксис команд окончательно проверяет клиент PoE 2."""
    if not text.strip():
        raise ValueError("Пустой фильтр")
    for block in text.strip().split("\n\n"):
        lines = [
            line.strip() for line in block.splitlines() if line.strip() and not line.startswith("#")
        ]
        if not lines:
            continue
        if lines[0] not in ("Show", "Hide") or len(lines) < 2:
            raise ValueError(f"Некорректный блок фильтра: {block.splitlines()[0]}")
        for line in lines[1:]:
            if line in ("Show", "Hide") or line.count('"') % 2 or "\x00" in line:
                raise ValueError(f"Некорректная строка фильтра: {line}")


def output_path(settings):
    folder = settings.get("output_dir")
    name = validate_name(settings.get("profile_name", DEFAULT_NAME))
    return (Path(folder) if folder else OUTPUT.parent) / f"{name}.filter"


def missing_sounds(text, folder):
    names = re.findall(r'^CustomAlertSound(?:Optional)? "([^"]+)"', text, re.MULTILINE)
    return sorted(
        {
            name
            for name in names
            if Path(name).name == name
            and not (OUTPUT.parent / name).is_file()
            and not (folder / name).is_file()
        }
    )


def export_sounds(text, folder):
    # Исходные звуки остаются в output, даже если пользователь сменил папку сборки.
    names = re.findall(r'^CustomAlertSound(?:Optional)? "([^"]+)"', text, re.MULTILINE)
    for name in sorted(set(names)):
        if Path(name).name != name or Path(name).suffix.lower() not in (".mp3", ".wav"):
            continue
        source = OUTPUT.parent / name
        target = folder / name
        if not source.is_file():
            if name.startswith("loot_") and not target.is_file():
                raise FileNotFoundError(f"Выберите звук заново — {name}")
            continue
        if target.exists():
            if source.samefile(target) or source.read_bytes() == target.read_bytes():
                continue
            raise FileExistsError(f"В папке уже есть другой звук с именем {name}")
        data = source.read_bytes()
        with target.open("xb") as file:
            file.write(data)


def build(settings):
    text = generate(settings)
    path = output_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    export_sounds(text, path.parent)
    save(path, text)
    return path
