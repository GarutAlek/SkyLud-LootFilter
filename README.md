# SkyLud LootFilter

Редактор лут-фильтров для **Path of Exile 2** на Windows x64. Интерфейс на русском языке.

SkyLud берёт цены вашей лиги с [poe.ninja](https://poe.ninja/poe2/economy) и группирует предметы по стоимости. Для каждого тира можно выбрать цвет, размер текста, значок и звук. Отдельно настраиваются экипировка, флаконы, золото и Waystones.

## Запуск

**Готовая сборка.** На странице [сборок Windows](https://github.com/GarutAlek/SkyLud-LootFilter/actions/workflows/windows.yml) откройте последний успешный запуск и скачайте архив из **Artifacts**. Для скачивания нужен вход в GitHub. Распакуйте оба ZIP-архива по очереди и запустите `SkyLud LootFilter.exe`. Оставьте папку `_internal` рядом с программой.

**Из исходников.** Установите [Python 3.12](https://www.python.org/downloads/windows/) и откройте PowerShell в папке проекта. Выполните команды по порядку.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Как подключить фильтр

1. Создайте профиль, выберите лигу и дождитесь загрузки цен.
2. В PoE 2 откройте **Options → Game → Item Filter** и нажмите значок папки.
3. В SkyLud нажмите **Выбрать папку…**, укажите эту папку и нажмите **Собрать фильтр**.
4. Выберите фильтр в игре. После изменения настроек или цен соберите его заново и перезагрузите в игре.

[Настройки и примеры](GUIDE.md) · [Сообщить об ошибке](https://github.com/GarutAlek/SkyLud-LootFilter/issues) · [Изменения](CHANGELOG.md)

Проект не связан с Grinding Gear Games и не одобрен компанией. [MIT](LICENSE) · [Сторонние материалы](THIRD_PARTY_NOTICES.md)
