"""Распределение предметов по тирам и сборка текста фильтра."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from math import isfinite

from . import endgame


def tier_keys(group):
    return [key for key, rule in group["tiers"].items() if "minimum" in rule]


def upgrade_profile(settings):
    for rule in settings.get("equipment", {}).get("classes", {}).values():
        rule.pop("BaseEnergyShield", None)
    for group in settings["categories"].values():
        tiers = group["tiers"]
        # Старые профили с двумя тирами предшествуют настраиваемому числу тиров.
        if not group.get("custom_tiers") and len(tier_keys(group)) == 2:
            tiers.setdefault("tier_3", {"style": "style_3", "minimum": "1 exalted"})
        keys = sorted(tier_keys(group), key=lambda key: int(key.split("_")[1]))
        for key in keys:
            tiers[key].setdefault("visible", True)
        group["tiers"] = {key: tiers[key] for key in (*keys, "tier_Hide", "tier_exception")}
    return settings


def change_tiers(group, remove=None):
    """Перенумеровываем правила целиком, сохраняя их оформление и валюту."""
    tiers = group["tiers"]
    keys = tier_keys(group)
    rules = [tiers[key] for key in keys]
    if remove is not None:
        if len(rules) <= 1:
            raise ValueError("Оставьте хотя бы один ценовой тир")
        rules.pop(keys.index(remove))
    else:
        amount, unit = parse_minimum(rules[-1]["minimum"])
        index = len(rules)
        if not amount:
            # Ниже нуля цены нет, поэтому вставляем перед нулевым порогом.
            index -= 1
            amount, unit = parse_minimum(rules[index - 1]["minimum"]) if index else (Decimal(2), unit)
        rule = deepcopy(rules[max(0, index - 1)])
        rule.update(minimum=f"{(amount / 2).normalize():f} {unit}", visible=True)
        rules.insert(index, rule)
    group["custom_tiers"] = True
    group["tiers"] = {f"tier_{i}": rule for i, rule in enumerate(rules, 1)}
    for key in ("tier_Hide", "tier_exception"):
        group["tiers"][key] = tiers[key]


def parse_minimum(text):
    """Порог можно редактировать и без загруженных курсов валют."""
    parts = text.lower().replace(",", ".").split()
    if len(parts) != 2:
        raise ValueError("Введите минимальную цену и валюту")
    amount, unit = parts
    if unit not in ("divine", "exalted", "chaos"):
        raise ValueError(f"Неизвестная валюта: {unit}")
    try:
        number = Decimal(amount)
    except InvalidOperation:
        raise ValueError("Введите число для каждого тира") from None
    if not number.is_finite() or number < 0 or not isfinite(float(number)):
        raise ValueError("Цена должна быть конечным неотрицательным числом")
    return number, unit


def minimum(text, currency):
    amount, unit = parse_minimum(text)
    # Цены в кэше хранятся в Divine Orb. Валюта отображения на расчёт не влияет.
    rate = 1 if unit == "divine" else currency.get(unit, {}).get("price")
    if not rate or rate <= 0 or not isfinite(rate):
        raise ValueError("Обновите категорию Currency")
    value = float(amount) * rate
    if not isfinite(value):
        raise ValueError("Слишком большая цена")
    return value


def thresholds(group, currency):
    tiers = group["tiers"]
    limits = [
        (key, minimum(rule["minimum"], currency)) for key, rule in tiers.items() if "minimum" in rule
    ]
    if any(a <= b for (_, a), (_, b) in pairwise(limits)):
        raise ValueError("Цена каждого следующего тира должна быть ниже предыдущей")
    return limits


def item_tiers(group, items, currency):
    """Определяем тир каждого предмета по его собственной цене."""
    limits = thresholds(group, currency)
    exceptions = set(group["exceptions"])
    result = {}
    for item_id, item in items.items():
        price = item.get("price")
        # Отсутствие цены не означает, что предмет дешёвый.
        if item_id in exceptions or price is None:
            result[item_id] = "tier_exception"
        else:
            result[item_id] = next((k for k, limit in limits if price >= limit), "tier_Hide")
    return result


def tier_order(group):
    """Исключения идут первыми, затем ценовые тиры по убыванию и в конце скрытие."""
    yield "tier_exception"
    for key, rule in group["tiers"].items():
        if "minimum" in rule:
            yield key
    yield "tier_Hide"


def base_tiers(group, items, assigned):
    # Несколько уникальных предметов могут иметь одну базу (например, Diamond).
    # Выбираем самое приоритетное правило для базы, не меняя личные тиры в таблице.
    priority = {tier: index for index, tier in enumerate(tier_order(group))}
    field = "basetype" if group["unique"] else "name"
    result = {}
    for item_id, item in items.items():
        base = item[field]
        if not base:
            raise ValueError(f"Не указана база предмета: {item_id}")
        tier = assigned[item_id]
        if base not in result or priority[tier] < priority[result[base]]:
            result[base] = tier
    return result


def classify(group, items, currency):
    assigned = item_tiers(group, items, currency)
    buckets = {tier: set() for tier in tier_order(group)}
    for base, tier in base_tiers(group, items, assigned).items():
        buckets[tier].add(base)
    return buckets


def category_blocks(name, group, prices, styles):
    buckets = classify(group, prices[name], prices["Currency"])
    for key, bases in buckets.items():
        if not bases:
            continue
        tier = group["tiers"][key]
        action, *default_design = styles[tier["style"]]
        design = tier.get("design", default_design)
        if not tier.get("visible", True):
            action, design = "Hide", []

        lines = [f"# {name} / {key}", action]
        if group["unique"]:
            lines.append("Rarity Unique")
        lines.extend(design)
        for conditions in endgame.base_conditions(name, bases):
            yield "\n".join([*lines, *conditions])


def render(profile, prices):
    # Игра обрабатывает правила сверху вниз. Защиту образцовых предметов
    # ставим до скрытия, а подсветку всего неизвестного оставляем последней.
    visible = profile.get("visible_waystones", endgame.WAYSTONE_TIERS)
    blocks = [
        "# FILTER BY SKYLUD",
        *endgame.gold_blocks(profile.get("gold_minimum", 1), profile.get("hide_gold", False)),
        *endgame.protection(visible, profile.get("equipment")),
    ]
    for name, group in profile["categories"].items():
        try:
            blocks.extend(category_blocks(name, group, prices, profile["styles"]))
        except (KeyError, ValueError) as error:
            raise ValueError(f"{name}: {error}") from error
    blocks.extend(endgame.equipment(profile.get("equipment", {})))
    blocks.append(endgame.block("Unknown items", [], endgame.UNKNOWN))
    return "\n\n".join(blocks) + "\n"
