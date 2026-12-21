"""Правила для эндгейма. Порядок блоков определяет приоритет правил."""

import json
import re
from collections import defaultdict
from pathlib import Path

# Приоритетный показ начинается на один сокет выше обычного лимита класса.
SOCKET_GROUPS = {
    3: [
        "Body Armours",
        "Bows",
        "Crossbows",
        "Quarterstaves",
        "Staves",
        "Talismans",
        "Traps",
        "Two Hand Maces",
        "Two Hand Swords",
    ],
    2: [
        "Boots",
        "Bucklers",
        "Crest Shields",
        "Daggers",
        "Foci",
        "Gloves",
        "Helmets",
        "One Hand Maces",
        "One Hand Swords",
        "Sceptres",
        "Spears",
        "Targes",
        "Tower Shields",
        "Wands",
    ],
}
SOCKET_MINIMUM = {name: count for count, names in SOCKET_GROUPS.items() for name in names}
ACCESSORIES = {"Amulets", "Belts", "Quivers", "Rings"}
CLASSES = sorted(SOCKET_MINIMUM.keys() | ACCESSORIES)
RARITIES = ("Normal", "Magic", "Rare")
FIELDS = {"ItemLevel": "Уровень предмета", "Quality": "Качество, %", "Sockets": "Сокеты"}
BASES = json.loads(
    (Path(__file__).resolve().parents[1] / "resources/bases.json").read_text(encoding="utf8")
)["classes"]
FLASKS = ("Life Flasks", "Mana Flasks")
FLASK_TIERS = ("Lesser", "Medium", "Greater", "Grand", "Giant", "Colossal",
               "Gargantuan", "Transcendent", "Ultimate")
for flask_class in FLASKS:
    BASES[flask_class] = {f"{tier} {flask_class[:-1]}": {} for tier in FLASK_TIERS}

ARMOUR = {
    "Body Armours",
    "Boots",
    "Gloves",
    "Helmets",
    "Bucklers",
    "Crest Shields",
    "Foci",
    "Targes",
    "Tower Shields",
}
WEAPONS = set(CLASSES) - ARMOUR - ACCESSORIES
DEFENCES = ("Armour", "Evasion", "EnergyShield")


def best_bases(cls, catalog, count=3):
    groups = defaultdict(list)
    for name, stats in catalog.items():
        if name.casefold().startswith("runeforged "):
            continue
        fields = DEFENCES if cls in ARMOUR else ("Damage",)
        group = tuple(key for key in fields if stats.get(key, 0) > 0)
        if group:
            groups[group].append(name)
    best = set()
    for fields, names in groups.items():
        # Для гибридных баз сравниваем доли от максимума в своей группе.
        # Иначе броня почти всегда перевешивала бы энергощит из-за разницы в числах.
        maxima = {k: max(catalog[n][k] for n in names) for k in fields}

        def rank(name, fields=fields, maxima=maxima):
            item = catalog[name]
            score = sum(item[k] / maxima[k] for k in fields)
            return (-round(score, 9), -item.get("requires", 0), name)

        best.update(sorted(names, key=rank)[:count])
    return best


TOP = {cls: best_bases(cls, BASES[cls]) for cls in ARMOUR | WEAPONS}


def class_minimum(cls, rule):
    default = 80 if cls in ARMOUR else 81 if cls in WEAPONS else 0
    return rule.get("minimum_ilvl", rule.get("ItemLevel", default))


def set_class_minimum(rule, value):
    """Меняем пороги видимых баз. Значение None означает, что редкость скрыта."""
    if not 0 <= value <= 100:
        raise ValueError("Уровень должен быть от 0 до 100")
    rule["minimum_ilvl"] = value
    if "ItemLevel" in rule:
        rule["ItemLevel"] = value
    for levels in (rule.get("levels", {}), *rule.get("bases", {}).values()):
        for rarity in RARITIES:
            if levels.get(rarity) is not None:
                levels[rarity] = value


def effective_rule(cls, rule):
    minimum = class_minimum(cls, rule)
    if cls not in TOP:
        if "minimum_ilvl" not in rule:
            return rule
        return {**rule, "levels": {r: level_for(rule, r) for r in RARITIES}}
    count = int(rule.get("top_count", 3))
    if count < 0:
        raise ValueError("Количество баз не может быть отрицательным")
    best = TOP[cls] if count == 3 else best_bases(cls, BASES[cls], count)
    levels = {}
    automatic = set()
    bases = {}
    for rarity in RARITIES:
        if rarity in rule.get("levels", {}) or "ItemLevel" in rule or rarity in rule:
            levels[rarity] = level_for(rule, rarity)
        elif TOP[cls]:
            automatic.add(rarity)
            levels[rarity] = None
            for base in best:
                bases.setdefault(base, {})[rarity] = minimum
        else:
            levels[rarity] = minimum
    # Настройки конкретной базы важнее автоматического рейтинга.
    for name, values in rule.get("bases", {}).items():
        bases.setdefault(name, {}).update(values)
    return {**rule, "levels": levels, "bases": bases, "automatic": automatic}


SPECIAL = [
    "SetFontSize 45",
    "SetTextColor 255 255 255 255",
    "SetBorderColor 80 255 235 255",
    "SetBackgroundColor 0 62 70 245",
    "MinimapIcon 0 Cyan Diamond",
    "PlayEffect Cyan",
    "PlayAlertSound 6 180",
]
GOLD = ["SetFontSize 28", "SetTextColor 193 165 109 230", "SetBackgroundColor 20 18 12 135"]
MAP = ["SetFontSize 33", "SetTextColor 212 225 238 255", "SetBackgroundColor 14 21 32 220"]
HIGH_MAP = [
    "SetFontSize 44",
    "SetTextColor 255 245 165 255",
    "SetBorderColor 255 210 72 255",
    "SetBackgroundColor 65 42 5 245",
    "MinimapIcon 1 Yellow Square",
    "PlayEffect Yellow",
]
UNKNOWN = [
    "SetFontSize 40",
    "SetTextColor 255 255 255 255",
    "SetBorderColor 255 106 210 255",
    "SetBackgroundColor 76 16 70 230",
    "MinimapIcon 1 Pink Pentagon",
]


def quoted(values):
    return " ".join(f'"{name}"' for name in values)


def block(title, conditions, design=None):
    action = "Hide" if design is None else "Show"
    return "\n".join([f"# {title}", action, *conditions, *(design or [])])


EXCEPTIONAL_QUALITY = 21

WAYSTONE_TIERS = tuple(range(1, 17))


def waystone_blocks(visible):
    visible = set(visible)
    if not visible.issubset(WAYSTONE_TIERS):
        raise ValueError("Недопустимый тир Waystone")
    common = ['Class == "Waystones"']
    if not visible:
        return [block("Waystones", common)]
    # Соседние тиры с одинаковым оформлением объединяем в один диапазон.
    ranges = []
    for tier in WAYSTONE_TIERS:
        design = HIGH_MAP if tier >= 15 else MAP
        if tier not in visible:
            design = None
        if not ranges or ranges[-1][1] != design:
            ranges.append((tier, design))
    blocks = []
    for tier, design in reversed(ranges):
        if tier == 1:
            blocks.append(block("Waystones", common, design))
        else:
            blocks.append(block(f"Waystones {tier}+", [*common, f"WaystoneTier >= {tier}"], design))
    return blocks


def protection_limits(options, name):
    rule = options.get("classes", {}).get(name, {})
    quality = rule.get("show_quality", options.get("show_quality", EXCEPTIONAL_QUALITY))
    # Старые профили могли сохранить пороги для классов без обычных гнёзд.
    sockets = rule.get("show_sockets", SOCKET_MINIMUM[name]) if name in SOCKET_MINIMUM else 0
    if not (0 <= quality <= 100 and 0 <= sockets <= 6):
        raise ValueError(f"{name} — проверьте пороги показа")
    return quality, sockets


def forced_hide_blocks(name, rule):
    """Объединяем базы только при полном совпадении выбранных редкостей."""
    forced = defaultdict(list)
    for base, rarities in rule.get("force_hide", {}).items():
        if not base.strip() or re.search(r'["\\\r\n]', base):
            raise ValueError("Недопустимое название базы")
        selected = tuple(r for r in RARITIES if r in rarities)
        if selected:
            forced[selected].append(base)
    # Явный запрет действует до обоих правил подсветки и не затрагивает Unique.
    for selected, bases in forced.items():
        for i in range(0, len(bases), 40):
            yield block(
                "Forced hide",
                [
                    f'Class == "{name}"',
                    "Rarity " + " ".join(selected),
                    "BaseType == " + quoted(bases[i : i + 40]),
                ],
            )


def gold_blocks(minimum=1, hidden=False):
    if type(minimum) is not int or not 1 <= minimum <= 2_147_483_647:
        raise ValueError("Минимум золота должен быть целым числом от 1 до 2 147 483 647.")
    if not isinstance(hidden, bool):
        raise TypeError("Проверьте настройку видимости золота.")
    gold = ['BaseType == "Gold"']
    if hidden:
        return [block("Gold", gold)]
    if minimum == 1:
        return [block("Gold", gold, GOLD)]
    return [
        block("Gold", [*gold, f"StackSize >= {minimum}"], GOLD),
        block("Gold", gold),
    ]


def protection(visible_waystones=WAYSTONE_TIERS, options=None):
    options = options or {}
    blocks = waystone_blocks(visible_waystones)
    qualities, sockets = defaultdict(list), defaultdict(list)
    flask_quality = []
    for name in (*CLASSES, "Jewels", *FLASKS):
        rule = options.get("classes", {}).get(name, {})
        blocks.extend(forced_hide_blocks(name, rule))
        quality, count = protection_limits(options, name)
        if quality:
            if name in FLASKS:
                flask_quality.append(block(
                    "Flask quality", [f'Class == "{name}"', "Rarity Normal Magic", f"Quality >= {quality}"],
                    SPECIAL,
                ))
            else:
                qualities[quality].append(name)
        if count:
            sockets[count].append(name)
    for quality, names in qualities.items():
        blocks.append(
            block(
                "Exceptional quality",
                [f"Quality >= {quality}", "Class == " + quoted(sorted(names))],
                SPECIAL,
            )
        )
    blocks.extend(flask_quality)
    for count, names in sockets.items():
        blocks.append(
            block("Exceptional sockets", [f"Sockets >= {count}", "Class == " + quoted(names)], SPECIAL)
        )
    return blocks


def level_for(rule, rarity):
    legacy = rule.get("minimum_ilvl", rule.get("ItemLevel", 0)) if rule.get(rarity, True) else None
    return rule.get("levels", {}).get(rarity, legacy)


def rarity_blocks(name, rule):
    blocks = []
    for rarity in (RARITIES[:2] if name in FLASKS else RARITIES):
        common = [f'Class == "{name}"', f"Rarity {rarity}"]
        groups = {}
        default = level_for(rule, rarity)
        for base, values in rule.get("bases", {}).items():
            if not base.strip() or re.search(r'["\\\r\n]', base):
                raise ValueError("Недопустимое название базы")
            level = values.get(rarity, default)
            if level != default:
                groups.setdefault(level, []).append(base)
        for level, bases in groups.items():
            tests = [*common, "BaseType == " + quoted(sorted(bases))]
            if level is not None:
                if int(level) < 0:
                    raise ValueError("Отрицательный уровень")
                if level:
                    blocks.append(block(name, [*tests, f"ItemLevel < {int(level)}"]))
                blocks.append(block(name, tests, []))
            else:
                blocks.append(block(name, tests))
        if rarity in rule.get("automatic", ()):
            # Не скрываем весь класс целиком: новая база может ещё не попасть в справочник.
            known = sorted(
                base
                for base in BASES[name].keys() | rule["bases"].keys()
                if rule["bases"].get(base, {}).get(rarity) is None
            )
            for start in range(0, len(known), 40):
                blocks.append(block(name, [*common, "BaseType == " + quoted(known[start : start + 40])]))
        elif default is None:
            blocks.append(block(name, common))
        else:
            if int(default) > 0:
                blocks.append(block(name, [*common, f"ItemLevel < {int(default)}"]))
            if TOP.get(name):
                blocks.append(block(name, common, []))
    return blocks


def equipment(options):
    blocks = []
    bases = options.get("hidden", [])
    if bases:
        if any(not base.strip() or re.search(r'["\r\n]', base) for base in bases):
            raise ValueError("Введите названия баз без кавычек, по одной на строку")
        blocks.append(
            block(
                "Hidden bases",
                [
                    "Rarity Normal Magic Rare",
                    "Class == " + quoted(CLASSES),
                    "BaseType == " + quoted(sorted(set(bases))),
                ],
            )
        )
    for name in [*CLASSES, "Jewels", *FLASKS]:
        rule = effective_rule(name, options.get("classes", {}).get(name, {}))
        rarities = RARITIES[:2] if name in FLASKS else RARITIES
        common = [f'Class == "{name}"', "Rarity " + " ".join(rarities)]
        for field in FIELDS:
            if field == "Sockets" and name not in SOCKET_MINIMUM:
                continue
            if field == "ItemLevel" and ("levels" in rule or "bases" in rule):
                continue
            value = int(rule.get(field, 0))
            if value < 0:
                raise ValueError(f"{name} — отрицательный порог")
            if value:
                blocks.append(block(f"{name} / {field}", [*common, f"{field} < {value}"]))
        if "levels" in rule or "bases" in rule:
            blocks.extend(rarity_blocks(name, rule))
            continue
        disabled = [r for r in rarities if not rule.get(r, True)]
        if disabled:
            blocks.append(block(name, [common[0], "Rarity " + " ".join(disabled)]))
    blocks.append(block("Flasks", ["Class == " + quoted(FLASKS), "Rarity Normal Magic"], []))
    blocks.append(block("Jewels", ['Class == "Jewels"', "Rarity Normal Magic Rare"], []))
    blocks.append(
        block(
            "Other equipment",
            ["Class == " + quoted([c for c in CLASSES if not TOP.get(c)]), "Rarity Normal Magic Rare"],
            [],
        )
    )
    return blocks


def base_conditions(category, bases):
    # В названии с poe.ninja уровень камня записан в скобках.
    # В фильтре он задаётся отдельным условием GemLevel.
    groups = {}
    for base in sorted(bases):
        match = re.fullmatch(r"(.+) \(Level (\d+)\)", base) if category == "Uncut Gems" else None
        name, level = match.groups() if match else (base, None)
        groups.setdefault(level, []).append(name)
    for level, names in groups.items():
        yield ([f"GemLevel {level}"] if level else []) + ["BaseType == " + quoted(names)]
