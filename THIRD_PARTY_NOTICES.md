# Сторонние материалы SkyLud LootFilter

[MIT](LICENSE) распространяется на оригинальный код и документацию SkyLud LootFilter. Материалы других авторов сохраняют собственные условия использования. Указание источника само по себе не даёт разрешения на распространение.

## Игра и данные

SkyLud LootFilter — независимый инструмент. Проект не связан с Grinding Gear Games и не одобрен компанией.

- **Grinding Gear Games.** Права на Path of Exile, Path of Exile 2 и соответствующие игровые материалы принадлежат Grinding Gear Games и другим правообладателям. [Условия использования](https://www.pathofexile.com/legal/terms-of-use-and-privacy-policy) и [правила для разработчиков](https://www.pathofexile.com/developer/docs).
- **[PoE2DB](https://poe2db.tw/us/Items).** В поставке есть справочник `resources/bases.json` с названиями, характеристиками и адресами изображений. Источник указан внутри файла. В [уведомлении PoE2DB](https://poe2db.tw/us/General_disclaimer) отдельно упомянуты права GGG и лицензия материалов вики. Применимость этой лицензии ко всему справочнику не подтверждена.
- **[poe.ninja](https://poe.ninja/docs/api).** При обновлении приложение напрямую обращается к публичным экономическим API. Цены хранятся локально. API и данные не передаются под лицензией SkyLud LootFilter.
- **Изображения.** Иконки предметов загружаются с `assets.poe.ninja`, `web.poecdn.com` и `cdn.poe2db.tw`. В справочнике хранятся ссылки. Изображения предметов и локальный кеш не входят в репозиторий и архив программы.
- **Звуки.** Встроенные сигналы воспроизводит клиент игры по номеру. Аудиозаписи для предпрослушивания пользователь предоставляет самостоятельно. Записи не входят в репозиторий и Windows-сборку. Используйте только файлы, на которые у вас есть соответствующие права.

## Компоненты Windows-сборки

Этот раздел относится к собранной программе. В репозитории зависимости перечислены в `requirements.txt` и `requirements-build.txt`.

В папке `licenses/` размещены доступные тексты лицензий Python, Requests, urllib3, idna, certifi, charset-normalizer, Pillow и pygame-ce. Их условия применяются отдельно от MIT проекта.

- [Python](https://docs.python.org/3/license.html), [Tcl/Tk](https://www.tcl-lang.org/software/tcltk/license.html) и [PyInstaller](https://pyinstaller.org/en/stable/license.html).
- [Pygame Community Edition](https://github.com/pygame-community/pygame-ce) и [SDL](https://www.libsdl.org/license.php). Версии компонентов конкретной сборки указаны в `licenses/versions.txt`. [Исходный пакет версии 2.5.8](https://pypi.org/project/pygame-ce/2.5.8/#files).
- В комплект также входят динамические библиотеки обработки изображений, звука, TLS и среды выполнения Windows. Перед публичным выпуском следует сверить лицензии, уведомления и требования к предоставлению исходных текстов с фактическим составом архива.
