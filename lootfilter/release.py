"""Перенос профилей и сводка изменений цен без зависимости от Tk."""

import re
from copy import deepcopy
from datetime import datetime, timedelta

from . import endgame, service
from .engine import base_tiers, item_tiers, parse_minimum, tier_keys, upgrade_profile


def portable(settings):
    data = deepcopy(settings)
    data.pop("output_dir", None)
    return data


def load_copy(path):
    data = portable(service.read(path))
    default = service.read(service.DEFAULT)
    if not data["categories"] or not data["categories"].keys() <= default["categories"].keys():
        raise ValueError("Проверьте категории профиля")
    if data.get("display_currency", "divine") not in ("divine", "chaos", "exalted"):
        raise ValueError("Неизвестная валюта отображения")
    if data.get("league") and not data["league"].isalnum():
        raise ValueError("Некорректная лига")
    upgrade_profile(data)
    for name, group in data["categories"].items():
        keys = tier_keys(group)
        if keys != [f"tier_{i}" for i in range(1, len(keys) + 1)] or not keys:
            raise ValueError(f"{name} — проверьте нумерацию тиров")
        if not isinstance(group["exceptions"], list) or not all(
            isinstance(k, str) for k in group["exceptions"]
        ):
            raise ValueError(f"{name} — проверьте исключения")
        if group["unique"] != default["categories"][name]["unique"]:
            raise ValueError(f"{name} — неверный тип категории")
        for key in keys:
            value, unit = parse_minimum(group["tiers"][key]["minimum"])
            group["tiers"][key]["minimum"] = f"{value} {unit}"
            if not isinstance(group["tiers"][key]["visible"], bool):
                raise TypeError("Неверное значение видимости")
        for tier in group["tiers"].values():
            action, *style = data["styles"][tier["style"]]
            if action not in ("Show", "Hide"):
                raise ValueError("Некорректный стиль")
            for line in style + tier.get("design", []):
                command, *args = line.split()
                if command in ("SetTextColor", "SetBorderColor", "SetBackgroundColor") and (
                    len(args) not in (3, 4) or any(not 0 <= int(x) <= 255 for x in args)
                ):
                    raise ValueError("Некорректный цвет")
                if command == "SetFontSize" and (len(args) != 1 or not 1 <= int(args[0]) <= 45):
                    raise ValueError("Некорректный размер текста")
                if not re.fullmatch(
                    r'(?:SetFontSize|SetTextColor|SetBorderColor|SetBackgroundColor|PlayEffect|MinimapIcon|PlayAlertSound) [\w ]+|DisableDropSound|CustomAlertSound(?:Optional)? "[\w .-]+\.(?:mp3|wav)"(?: \d+)?',
                    line,
                ):
                    raise ValueError("Неподдерживаемая команда стиля или путь к звуку")
    endgame.gold_blocks(data.get("gold_minimum", 1), data.get("hide_gold", False))
    equipment = data.get("equipment", {})
    endgame.protection(data.get("visible_waystones", endgame.WAYSTONE_TIERS), equipment)
    endgame.equipment(equipment)
    return data


def stale_categories(slug, categories):
    dates = service.timestamps(slug)
    cutoff = (datetime.now() - timedelta(days=1)).isoformat()
    return [k for k in categories if str(dates.get(k, "")) < cutoff]


def catalog(settings, prices):
    """Тир общей базы может отличаться от тира отдельного уникального предмета."""
    for category, group in settings["categories"].items():
        items = prices.get(category, {})
        if not items:
            continue
        try:
            tiers = item_tiers(group, items, prices.get("Currency", {}))
            bases = base_tiers(group, items, tiers)
        except (ValueError, KeyError):
            continue
        for key, item in items.items():
            base = item["basetype" if group["unique"] else "name"]
            tier = bases[base]
            rule = group["tiers"][tier]
            visible = rule.get("visible", True) and settings["styles"][rule["style"]][0] == "Show"
            yield (category, key), (item["name"], item.get("price"), tier, visible)


def price_changes(settings, old, new):
    before = dict(catalog(settings, old))
    changes = []
    for key, current in catalog(settings, new):
        previous = before.get(key)
        if previous and previous != current:
            changes.append((key[0], previous, current))
    return sorted(changes, key=lambda row: (row[2][3] or not row[1][3], row[1][2] == row[2][2], row[0]))


def summary(settings, prices):
    rows = [row for _, row in catalog(settings, prices)]
    shown = sum(row[3] for row in rows)
    expensive = [name for name, price, _, visible in rows if not visible and (price or 0) >= 1]
    result = [
        f"Категории цен · {len(settings['categories'])}",
        f"Предметов в категориях · {len(rows)}",
        f"Показано · {shown}    Скрыто · {len(rows) - shown}",
        f"Без цены · {sum(row[1] is None for row in rows)}",
    ]
    if expensive:
        result.append(f"Скрыты от 1 Divine Orb ({len(expensive)}) · " + ", ".join(expensive[:5]))
    stale = stale_categories(settings["league"], settings["categories"])
    if stale:
        result.append("Цены старше суток или без даты · " + ", ".join(stale))
    return "\n".join(result)
