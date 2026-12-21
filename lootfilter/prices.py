"""Получение цен poe.ninja для одной категории."""

import os
import re
from hashlib import sha256
from time import time
from urllib.parse import urlencode

from . import APP_ID, __version__


def user_agent():
    contact = os.getenv("SKYLUD_CONTACT", "https://github.com/GarutAlek/SkyLud-LootFilter").strip()
    if contact and (not contact.isascii() or not contact.isprintable()):
        raise ValueError("SKYLUD_CONTACT должен содержать публичный URL или email в ASCII")
    return f"{APP_ID}/{__version__}" + (f" (contact: {contact})" if contact else "")


def economy_json(client, url, params=None, timeout=15):
    """После истечения срока хранения сверяем ETag с сервером."""
    from . import service

    params = params or {}
    key = sha256((url + "?" + urlencode(sorted(params.items()))).encode()).hexdigest()
    path = service.CACHE_DIR / "http" / (key + ".json")
    try:
        cached = service.read(path)
        if not isinstance(cached, dict) or "body" not in cached:
            cached = {}
    except (OSError, ValueError):
        cached = {}
    if cached and isinstance(cached.get("until"), (int, float)) and cached["until"] > time():
        return cached["body"]
    headers = {"User-Agent": user_agent()}
    if cached.get("etag"):
        headers["If-None-Match"] = cached["etag"]
    response = client.get(url, params=params, timeout=timeout, headers=headers)
    response.raise_for_status()
    unchanged = response.status_code == 304
    body = cached["body"] if unchanged else response.json()
    control = response.headers.get(
        "Cache-Control", cached.get("control", "") if unchanged else ""
    ).lower()
    if "no-store" in control:
        path.unlink(missing_ok=True)
        return body
    match = re.search(r"(?:^|,)\s*max-age=(\d+)", control)
    ttl = int(match[1]) if match and "no-cache" not in control else 0
    age = int(response.headers.get("Age", "0"))
    tag = response.headers.get("ETag", cached.get("etag") if unchanged else None)
    if ttl or tag:
        service.save_json(
            path, {"body": body, "etag": tag, "control": control, "until": time() + max(0, ttl - age)}
        )
    elif cached:
        path.unlink(missing_ok=True)
    return body


API = "https://poe.ninja/poe2/api/economy"
ENDPOINTS = {
    "stash": f"{API}/stash/current/item/overview",
    "exchange": f"{API}/exchange/current/overview",
}


def fetch_prices(session, league, category):
    url = ENDPOINTS[category["availableViews"]]
    return parse_prices(economy_json(session, url, {"league": league, "type": category["type"]}))


def price_in_divines(item, core, factor):
    if item.get("primaryValue") is not None:
        return item["primaryValue"] * factor
    volume_rate = item.get("maxVolumeRate")
    if not volume_rate:
        return None
    # На бирже курс может быть указан в обратную сторону и в другой валюте.
    currency = item["maxVolumeCurrency"]
    rate = 1 if currency == core.get("primary", "divine") else core["rates"][currency]
    return factor / volume_rate / rate


def parse_prices(data):
    # Биржа отдаёт названия отдельно от цен. В stash всё лежит в одной строке.
    # В кэше обе категории используют одну валюту — Divine Orb.
    core = data["core"]
    primary = core.get("primary", "divine")
    factor = 1 if primary == "divine" else core["rates"]["divine"]
    prices = {
        item["id"]: {"name": item["name"], "icon": item.get("image") or item.get("icon")}
        for item in data.get("items", [])
    }
    for item in data["lines"]:
        if "items" in data:
            row = prices.setdefault(item["id"], {"name": item.get("name") or item["id"]})
        else:
            row = prices[item["detailsId"]] = {"name": item["name"], "basetype": item["baseType"]}
        if item.get("icon") or item.get("image"):
            row["icon"] = item.get("icon") or item["image"]
        price = price_in_divines(item, core, factor)
        if price is not None:
            row["price"] = price
    return prices
