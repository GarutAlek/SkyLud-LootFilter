"""Загружаем только видимые иконки. Объекты Tk создаём в основном потоке."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from time import monotonic
from tkinter import ttk
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageTk

from . import service

CACHE = service.CACHE / "icons"
POOL = ThreadPoolExecutor(max_workers=3)


def window_icon(window):
    """Значки заголовка и панели задач для каждого окна Tk."""
    root = window
    while root.master is not None:
        root = root.master
    if not hasattr(root, "skylud_icons"):
        with Image.open(service.RESOURCES / "skylud.ico") as icon:
            root.skylud_icons = tuple(
                ImageTk.PhotoImage(icon.ico.getimage((size, size)), master=root)
                for size in (16, 32, 24, 48, 64, 256)
            )
        root.iconphoto(True, *root.skylud_icons)
    window.iconphoto(False, *root.skylud_icons)


def missing_icons(prices, league, leagues):
    """Для старых кешей ищем только иконки, не подменяя цены и состав лиги."""
    missing = {
        (category, key)
        for category, items in prices.items()
        for key, item in items.items()
        if not item.get("icon")
    }
    found = {}
    for other in leagues:
        if not missing:
            break
        if other == league:
            continue
        try:
            catalog = service.prices_for(other)
        except (OSError, ValueError):
            continue
        if not isinstance(catalog, dict):
            continue
        for category, key in missing.copy():
            items = catalog.get(category)
            item = items.get(key) if isinstance(items, dict) else None
            if isinstance(item, dict) and item.get("icon"):
                found[category, key] = item["icon"]
                missing.remove((category, key))
    return found


def thumbnail(url, size=32):
    path = CACHE / (sha256((url if size == 32 else f"{size}:{url}").encode()).hexdigest() + ".png")
    if path.exists():
        try:
            with Image.open(path) as image:
                return image.convert("RGBA")
        except OSError:
            pass
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in (
        "web.poecdn.com",
        "assets.poe.ninja",
        "cdn.poe2db.tw",
    ):
        return None
    response = requests.get(url, timeout=7, allow_redirects=False)
    response.raise_for_status()
    with Image.open(BytesIO(response.content)) as original:
        original.thumbnail((size, size), Image.Resampling.LANCZOS)
        image = original.convert("RGBA")
    CACHE.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return image


class Icons:
    def __init__(self, tree):
        self.tree = tree
        ttk.Style(tree).configure("Items.Treeview", rowheight=27)
        tree.configure(style="Items.Treeview", show="tree headings")
        tree.column("#0", width=49, stretch=False, anchor="center")
        self.sources = {}
        # Tk хранит имя картинки. Сами PhotoImage должны жить, пока открыта таблица.
        self.photos = {}
        self.pending = {}
        self.retry = {}
        tree.after(100, self.poll)

    def poll(self):
        for url, job in list(self.pending.items()):
            if job.done():
                del self.pending[url]
                try:
                    image = job.result()
                except (requests.RequestException, OSError, ValueError, Image.DecompressionBombError):
                    image = None
                if image is None:
                    self.retry[url] = monotonic() + 120
                else:
                    image.thumbnail((19, 19), Image.Resampling.LANCZOS)
                    tile = Image.new("RGBA", (30, 20))
                    tile.alpha_composite(image, ((20 - image.width) // 2, (20 - image.height) // 2))
                    self.photos[url] = ImageTk.PhotoImage(tile, master=self.tree)
        rows = self.tree.get_children()
        first, last = self.tree.yview()
        if self.tree.winfo_ismapped():
            for key in rows[int(first * len(rows)) : int(last * len(rows)) + 2]:
                url = self.sources.get(key)
                if not url:
                    continue
                if url in self.photos:
                    if not self.tree.item(key, "image"):
                        self.tree.item(key, image=self.photos[url])
                elif (
                    len(self.pending) < 6
                    and url not in self.pending
                    and self.retry.get(url, 0) <= monotonic()
                ):
                    self.pending[url] = POOL.submit(thumbnail, url)
        self.tree.after(120, self.poll)


class HoverIcon:
    def __init__(self, tree, source):
        self.tree = tree
        self.source = source
        self.window = None
        self.url = None
        self.timer = None
        tree.bind("<Motion>", self.move)
        for event in ("<Leave>", "<MouseWheel>", "<ButtonPress>", "<Destroy>", "<Unmap>"):
            tree.bind(event, self.hide, add="+")

    def hide(self, event=None):
        if self.timer:
            self.tree.after_cancel(self.timer)
            self.timer = None
        if self.window:
            self.window.destroy()
            self.window = None
        self.url = None

    def move(self, event):
        key = self.tree.identify_row(event.y)
        url = self.source(key) if key else None
        if url == self.url:
            return
        self.hide()
        if url:
            self.url = url
            self.timer = self.tree.after(280, self.start)

    def start(self):
        self.future = POOL.submit(thumbnail, self.url, 104)
        self.poll()

    def poll(self):
        import tkinter as tk

        self.timer = None
        if not self.future.done():
            self.timer = self.tree.after(70, self.poll)
            return
        if self.future.exception() or self.future.result() is None:
            return
        x, y = self.tree.winfo_pointerxy()
        if self.source(self.tree.identify_row(y - self.tree.winfo_rooty())) != self.url:
            self.hide()
            return
        self.window = tk.Toplevel(self.tree)
        self.window.overrideredirect(True)
        self.window.geometry(f"+{min(x + 20, self.tree.winfo_screenwidth() - 132)}+{max(0, y - 60)}")
        self.photo = ImageTk.PhotoImage(self.future.result(), master=self.tree)
        tk.Label(self.window, image=self.photo, bg="#19212b", padx=8, pady=8).pack()
