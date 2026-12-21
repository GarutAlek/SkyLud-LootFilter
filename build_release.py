"""Сборка портативного SkyLud LootFilter для Windows из отдельного окружения."""

import hashlib
import shutil
import subprocess
import sys
import tempfile
from importlib import metadata
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lootfilter import APP_ID, APP_NAME, __version__

ROOT = Path(__file__).resolve().parent
NAME = f"{APP_ID}-{__version__}-windows-x64"


def verify_archive(archive, *, runtime=False):
    """Проверяем содержимое готового ZIP до переноса в dist."""
    private = {"cache", "profiles", "output", "logs", "sounds", ".git", ".idea"}
    with ZipFile(archive) as package:
        home = str(Path.home())
        markers = [
            s.encode(enc)
            for s in (home, home.replace("\\", "/"))
            for enc in ("utf8", "utf-16le")
        ]
        for name in package.namelist():
            if not runtime and name == f"{APP_NAME}/_internal/base_library.zip":
                verify_archive(BytesIO(package.read(name)), runtime=True)
                continue
            path = Path(name.lower())
            if private.intersection(path.parts) or path.suffix in {
                ".mp3",
                ".wav",
                ".ogg",
                ".flac",
                ".log",
                ".filter",
                ".zip",
            }:
                raise ValueError(f"Локальный файл в архиве: {name}")
            # Чтение каждого файла также проверяет CRC.
            data = package.read(name)
            if any(marker in data for marker in markers):
                raise ValueError(f"Личный путь в архиве: {name}")


def build():
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        raise SystemExit("Для сборки нужен 64-битный Python на Windows")
    if any(ROOT.glob("test*.py")):
        subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-p", "test*.py"],
            check=True,
            cwd=ROOT,
        )
    else:
        print("Локальные тесты отсутствуют. Проверки архива и EXE остаются включены.")
    dest = ROOT / "dist"
    dest.mkdir(exist_ok=True)
    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        folder = Path(tmp)
        spec = folder / "version.txt"
        version = tuple(map(int, __version__.split("-")[0].split("."))) + (0,)
        spec.write_text(
            f"""VSVersionInfo(
          ffi=FixedFileInfo(filevers={version},prodvers={version},mask=63,flags=0,OS=262148,fileType=1,subtype=0,date=(0,0)),
          kids=[StringFileInfo([StringTable('040904B0',[
          StringStruct('FileDescription','{APP_NAME}'),
          StringStruct('ProductName','{APP_NAME}'),
          StringStruct('FileVersion','{__version__}'),
          StringStruct('ProductVersion','{__version__}')])]),
          VarFileInfo([VarStruct('Translation',[1033,1200])])])""",
            encoding="utf8",
        )
        args = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--windowed",
            "--onedir",
            "--noupx",
            "--name",
            APP_NAME,
            "--specpath",
            str(folder),
            "--workpath",
            str(folder / "work"),
            "--distpath",
            str(folder / "app"),
            "--version-file",
            str(spec),
            "--icon",
            str(ROOT / "resources/skylud.ico"),
            "--add-data",
            str(ROOT / "lootfilter/categories.json") + ";lootfilter",
        ]
        for file in ("default.json", "bases.json", "skylud.ico", "skylud.png"):
            args.extend(["--add-data", str(ROOT / "resources" / file) + ";resources"])
        subprocess.run([*args, str(ROOT / "main.py")], cwd=ROOT, check=True)
        app = folder / "app" / APP_NAME
        for document in ("README.md", "GUIDE.md", "CHANGELOG.md", "LICENSE", "THIRD_PARTY_NOTICES.md"):
            shutil.copyfile(ROOT / document, app / document)
        # Сохраняем тексты лицензий поставляемых библиотек рядом с приложением.
        for package in (
            "requests",
            "urllib3",
            "charset-normalizer",
            "idna",
            "certifi",
            "pillow",
            "pygame-ce",
        ):
            dist = metadata.distribution(package)
            for entry in dist.files or []:
                if entry.name.lower().startswith(
                    ("license", "copying", "notice", "lgpl")
                ):
                    target = app / "licenses" / package / entry.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(dist.locate_file(entry), target)
        shutil.copyfile(
            Path(sys.base_prefix) / "LICENSE.txt", app / "licenses/python.txt"
        )
        for terms in (Path(sys.base_prefix) / "tcl").glob("*/license.terms"):
            shutil.copyfile(terms, app / "licenses" / f"{terms.parent.name}.txt")
        versions = [f"Python {sys.version.split()[0]}"]
        for package in (
            "requests",
            "urllib3",
            "charset-normalizer",
            "idna",
            "certifi",
            "pillow",
            "pygame-ce",
            "pyinstaller",
        ):
            versions.append(f"{package} {metadata.version(package)}")
        (app / "licenses/versions.txt").write_text(
            "\n".join(versions) + "\n", encoding="utf8"
        )
        shutil.copyfile(ROOT / "RELEASE.md", app / "RELEASE.md")
        # Архив собирается до проверочного запуска. Логи и тестовые данные в него не попадут.
        archive = folder / (NAME + ".zip")
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as out:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    out.write(path, Path(APP_NAME) / path.relative_to(app))
        verify_archive(archive)
        check_dir = folder / "Проверка архива"
        with ZipFile(archive) as package:
            package.extractall(check_dir)
        unpacked = check_dir / APP_NAME
        subprocess.run(
            [str(unpacked / f"{APP_NAME}.exe"), "--self-test"],
            cwd=unpacked,
            timeout=60,
            check=True,
        )
        marker = unpacked / "logs/self-test.ok"
        if not marker.exists() or marker.read_text(encoding="utf8") != __version__:
            raise RuntimeError("Не удалось подтвердить версию распакованного EXE")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.replace(dest / archive.name)
        (dest / (archive.name + ".sha256")).write_text(
            f"{digest}  {archive.name}\n", encoding="ascii"
        )
        print(dest / archive.name, digest)


if __name__ == "__main__":
    build()
