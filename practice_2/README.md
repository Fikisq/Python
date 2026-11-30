# Практическая работа №2, вариант 13

Тема: веб-приложение с HTTP API для асинхронного извлечения звука
в формате OGG из файлов WebM.

## Этап 1. Утилита

Утилита принимает WebM-файл, извлекает первую аудиодорожку и сохраняет
OGG Vorbis. Видеодорожка в выходной файл не попадает.
Существующий выходной файл заменяется.

Нужен Python 3.12+ и FFmpeg с кодеками libvorbis, libopus, libvpx-vp9.
FFmpeg ищется в PATH, в переменной FFMPEG или в локальной Windows-папке
`%LOCALAPPDATA%/Programs/ffmpeg/*/bin`.
FFmpeg: https://ffmpeg.org/download.html

Все команды ниже выполняются из корня репозитория, где находится `practice_2`.
Дополнительной сборки нет.

```powershell
python -m practice_2.src.cli input.webm output.ogg
python -m practice_2.src.examples
python -m unittest practice_2.tests.test_cli -v
```

Из папки `practice_2` в PowerShell можно вызвать:

```powershell
.\run_cli.bat input.webm output.ogg
```

Пять примеров описаны в `examples/cases.json`: частоты 220, 440, 880, 330,
660 Гц и длительности 0.5, 1, 1.5, 2, 3 секунды. Команда examples создаёт
пять коротких видео с аудио и пять OGG в `data/examples`.
Бинарные примеры создаются локально и не хранятся в Git.

Проверенный запуск с FFmpeg 7.1:

```text
short.webm -> short.ogg 4668
one_second.webm -> one_second.ogg 5664
high_tone.webm -> high_tone.ogg 6857
two_seconds.webm -> two_seconds.ogg 8114
long_tone.webm -> long_tone.ogg 9772
```

Последнее число — размер результата в байтах; он может отличаться
между версиями FFmpeg. Тесты также читают OGG обратно через FFmpeg.

### Функции

- `cli.find_ffmpeg()` находит исполняемый файл FFmpeg.
- `cli.extract_audio(source, destination)` конвертирует файл и возвращает
  путь к OGG; ошибки входа и FFmpeg передаются вызывающему коду.
- `cli.main()` читает два пути из командной строки; при ошибке код выхода 1.
- `examples.generate_example(case, folder)` создаёт WebM по параметрам случая.
- `examples.main()` выполняет пять преобразований.

Тайм-аут одного преобразования `TASK_TIMEOUT` равен 120 секундам.

## Этап 2. HTTP API

Сервер использует стандартный `BaseHTTPRequestHandler` и файловую базу
`shelve` поверх `dbm.dumb`. После перезапуска записи остаются на диске.
В HTTP-слое нет стороннего веб-фреймворка.

Установка зависимостей тестирования и запуск:

```powershell
python -m pip install -r practice_2/requirements.txt
python -m practice_2.src.server --backend files
```

Из папки `practice_2` можно вызвать `.\install.bat`, затем `.\run.bat`.
Скрипты выбирают `.venv` корня репозитория, если она существует.
PyCharm следует открывать в корне репозитория, а не в отдельной папке `src`.

### Настройки и выполнение задач

- `--host`: адрес сервера, по умолчанию `127.0.0.1`.
- `--port`: порт сервера, по умолчанию `8052`.
- `--database`: путь базы; в текущей версии определяется выбранным backend.
- `--test-mode`: имитация успешного задания без запуска CLI и FFmpeg.
- `WORKERS = 2`: число фоновых обработчиков.
- `TIMEOUT = 130`: предельное время ожидания CLI в секундах.

`Command.argument` — путь к WebM, доступному на компьютере сервера.
Путь с пробелами передаётся одним аргументом subprocess, без командной оболочки.
Маршрут загрузки файлов в таблице задания отсутствует и не добавлен.

При добавлении команды сервер выставляет `processing=1` и передаёт задание
в фоновый поток. Тот вызывает CLI отдельным процессом через `subprocess.run`.
HTTP-запрос не ждёт окончания конвертации. Результат появляется в таблице Result,
а `processing` становится 0. Пока результата нет, `result_dump` возвращает `[]`.
В тестовом режиме результат создаётся сразу и содержит `output="test.ogg"`.

У результата `state` равно `done` или `error`; `failure` содержит описание
ошибки, `duration` — время выполнения в миллисекундах, `cache_hit` равно 0.
OGG сохраняются в `practice_2/data/audio`. Кэширование заданием не требуется.
Изменение завершённой команды не запускает задачу повторно.
Поле `processing` управляется сервером; выполняемую команду нельзя менять
или удалять. Агента с командами удалить нельзя. Удаление завершённой команды
удаляет и её результаты, поскольку отдельного маршрута удаления Result нет.

### Маршруты таблицы 13

Базовый путь: `/rest/api/v2.1/`. `:key`, `:agent`, `:command` — числа в пути.
Поиск использует точное совпадение переданных полей; без фильтров возвращаются
все подходящие записи. Параметры query string кодируются через urlencode.

| Метод | Маршрут | Данные | Метод клиента |
|---|---|---|---|
| PUT | add-agent/:key | XML: timestamp | agent_add |
| POST | prune-agent | query: key | agent_prune |
| POST | dump-agent | query: фильтры | agent_dump |
| PUT | revise-agent/:key | query: изменения | agent_revise |
| PUT | add-command/:key | XML: поля Command без key | command_add |
| POST | prune-command | query: key | command_prune |
| POST | dump-command/:agent | query: фильтры | command_dump |
| PUT | revise-command/:key | query: изменения | command_revise |
| POST | dump-result/:command | query: фильтры | result_dump |
| POST | dump-report | нет | report_dump |

Для запросов POST, PUT, PATCH первым проверяется `Content-Type: application/xml`.
Его отсутствие или неверное значение даёт 415. Далее для всех методов
проверяются `Accept: application/xml` и `Accept-Language: en`: нарушение даёт 406.
Проверки идут в порядке таблицы, до обработки маршрута.
Успешные операции возвращают 200; ошибки данных — 400, неизвестный маршрут — 404,
неподходящий HTTP-метод — 405. Тела ответов всегда XML.

Тело создания агента может быть обычным XML:

```xml
<agent><timestamp>2000</timestamp></agent>
```

Ответ содержит `ok` и `data`; при ошибке — `ok=false` и `error`.
Атрибут `type` в ответах сохраняет типы: int, bool, list, dict, null.
Строки экранируются стандартным ElementTree, в том числе символы `<` и `&`.

### Пример клиента

В отдельной Python Console при работающем сервере:

```python
from pathlib import Path
from time import time
from practice_2.src.client import ApiClient

api = ApiClient()
now = int(time())
api.agent_add(1, now)
api.command_add(
    10, timestamp=now,
    argument=str(Path("practice_2/data/examples/short.webm").resolve()),
    agent=1, description="audio", tags="demo", processing=0,
)
api.command_dump(1)
api.result_dump(10)
api.report_dump()
```

Примеры WebM предварительно создаются командой этапа 1. После появления результата
можно вызвать `api.command_prune(10)`, затем `api.agent_prune(1)` и повторить пример.

`report_dump` реализует формулу 13: Command.timestamp >= now - 360, левое
соединение по Command.key = Result.command, проекцию на tags и cache_hit.
Для команды без результата cache_hit равен null. Одинаковые пары не повторяются.
Время отчёта берётся на сервере; отдельного HTTP-параметра now нет.

### Тестирование и покрытие

```powershell
python -m unittest practice_2.tests.test_http_mbt -v
python -m unittest practice_2.tests.test_jobs -v
python -m coverage run --rcfile=practice_2/.coveragerc --data-file=practice_2/data/.coverage-files -m unittest practice_2.tests.test_http_mbt
python -m coverage report --rcfile=practice_2/.coveragerc --data-file=practice_2/data/.coverage-files --omit="*/sqlite_store.py"
```

MBT запускает настоящий HTTP-сервер на свободном порту во временной папке.
Вручную запускать сервер перед тестом не нужно. Hypothesis сам выбирает
последовательности правил: до 30 сценариев, до 25 шагов в каждом.
Правило редактирования выбирает существующую завершённую команду, чтобы
проверялось успешное изменение, а не только ошибки на неверных ключах.
Три независимых словаря хранят ожидаемое состояние агентов, команд и результатов.
После каждого шага `check_state` сверяет их с данными HTTP API и отчётом.
Для проверки левого соединения отдельное правило может подготовить
незавершённую задачу в хранилище сервера и записать ожидаемые поля в словарь.
Проверяются связи, ошибки, XML, обязательные заголовки, их приоритет,
граница шести минут и сохранение данных после перезапуска сервера.

Отчёт `coverage-stage2.txt` получен только запуском Hypothesis MBT.
Реальная конвертация проверяется отдельно в test_cli и test_jobs; она
не включена в это покрытие, поскольку MBT использует тестовый режим.
Ни один HTTP-обработчик из измерения не исключён.

### Основные функции и классы этапа 2

- `FileStore.open/all/put/delete/close` открывают базу, читают, сохраняют
  и удаляют записи на диске.
- `convert_fields` проверяет имена полей и переводит числовые значения из строк.
- `Model.find/get/add/revise/prune` выполняют поиск и изменение с проверкой связей.
- `Model.finish` записывает результат и завершает состояние обработки команды.
- `Model.report` вычисляет формулу 13.
- `Application` содержит десять одноимённых методов клиента для маршрутов.
- `ApiHandler.check_headers/dispatch/send_xml/handle_request` проверяют запрос,
  вызывают обработчик и формируют XML-ответ. Имена do_POST/do_PUT — стандартные
  точки входа BaseHTTPRequestHandler, связанные с общим методом handle_request.
- `ApiServer.server_close` дожидается заданий и закрывает хранилище.
- `TaskRunner.submit/execute/close` запускают задания, сохраняют итог и завершают пул.
- `ApiClient.request` возвращает HTTP-код и словарь, `call` возвращает data
  либо вызывает ApiError. Десять публичных методов перечислены в таблице выше.
- `xml_data.encode/decode` переводят данные в XML и обратно;
  `make_element/read_element` обрабатывают вложенные значения.

## Этап 3. SQLite через PonyORM

В текущей версии запуск по умолчанию использует SQLite:

```powershell
python -m pip install -r practice_2/requirements.txt
python -m practice_2.src.server
```

То же самое из папки `practice_2`: `.\install.bat`, затем `.\run.bat`.
Параметр `--backend sqlite` выбирает SQLite явно, `--backend files` — файловое
хранилище этапа 2. Путь по умолчанию: `data/sqlite/api.db` или `data/files/api.db`
внутри `practice_2`. Путь можно изменить параметром `--database`.
Данные между двумя backend автоматически не переносятся.

```powershell
python -m practice_2.src.server --backend sqlite --test-mode
python -m unittest practice_2.tests.test_sqlite_mbt -v
python -m unittest practice_2.tests.test_sqlite_jobs -v
python -m coverage run --rcfile=practice_2/.coveragerc --data-file=practice_2/data/.coverage-sqlite -m unittest practice_2.tests.test_sqlite_mbt
python -m coverage report --rcfile=practice_2/.coveragerc --data-file=practice_2/data/.coverage-sqlite
```

`SQLiteStore` заменяет только способ хранения: HTTP-маршруты, XML, клиент,
правила модели и вычисление отчёта остаются общими. Таблицы Agent, Command,
Result объявлены сущностями PonyORM. Поля agent и command — настоящие связи
с внешними ключами SQLite. Вручную SQL-запросы не составляются.
Чтение и изменение идут внутри `db_session`: при успехе транзакция фиксируется,
при ошибке откатывается. Соединение закрывается в том же потоке после операции.
Автоматическое удаление пробелов Pony отключено, чтобы XML-строки сохранялись
без изменений и API вело себя так же, как с файловой базой.

- `define_entities(database)` объявляет три сущности ER-диаграммы.
- `SQLiteStore.__init__` подключает файл и создаёт отсутствующие таблицы.
- `SQLiteStore.all` возвращает словари, отсортированные по ключу.
- `SQLiteStore.put` создаёт запись или изменяет существующую через ORM.
- `SQLiteStore.delete` удаляет запись через ORM.
- `SQLiteStore.close` освобождает соединение текущего потока.

`SQLiteMachine` наследует все MBT-сценарии этапа 2 и меняет только хранилище.
Проверяется в том числе повторное открытие той же базы после перезапуска.
Отчёт `coverage-stage3.txt` получен только Hypothesis-тестом HTTP API с SQLite.
Проценты относятся к строкам и ветвям, выбранным в `.coveragerc`.

## Запуск всех проверок и структура

```powershell
python -m unittest discover -s practice_2/tests -t . -v
```

В PyCharm откройте корень репозитория, выберите его `.venv` и запускайте
тесты через меню Run для папки tests или выбранного тестового файла.
Сервер перед тестами запускать не нужно: каждый MBT-сценарий использует
свой временный каталог и свободный порт.

```text
practice_2/
  src/cli.py             преобразование WebM -> OGG
  src/examples.py        пять воспроизводимых примеров
  src/model.py           правила модели и файловая база
  src/jobs.py            фоновые subprocess-задания
  src/xml_data.py        кодирование XML
  src/server.py          десять HTTP-маршрутов
  src/client.py          клиент таблица_действие
  src/sqlite_store.py    слой PonyORM/SQLite
  tests/test_cli.py      реальные пять преобразований
  tests/test_http_mbt.py Hypothesis для файловой базы
  tests/test_sqlite_mbt.py те же сценарии для SQLite
  tests/test_jobs.py     настоящий subprocess и ошибки
  tests/test_sqlite_jobs.py subprocess с SQLite
  examples/cases.json    параметры пяти примеров
  coverage-stage2.txt    сохранённое покрытие этапа 2
  coverage-stage3.txt    сохранённое покрытие этапа 3
```

Отдельный письменный отчёт не требуется. README и отчёты покрытия выполняют
требования методички. Зависимости: Hypothesis и coverage для тестов,
PonyORM для SQLite, FFmpeg как внешняя программа. Остальные модули стандартные.

## Практическая работа №3, вариант 13

ПР3 продолжает тот же XML API. В режиме `--queue-only` запрос
`PUT /rest/api/v2.1/add-command/:key` пишет Command с `processing=1`
и возвращается. Пока исполнитель не запущен, Result отсутствует.
Режимы ПР2 доступны обычным запуском сервера, без `--queue-only`. В режиме
очереди `--test-mode` глушит HTTP-журнал, но не подменяет результат.

Исполнитель открывает ту же SQLite базу через PonyORM, последовательно
обрабатывает ожидающие записи и вызывает прежнюю утилиту через subprocess.
После непустой выборки отметка `updated` принимает значение `triggered`
на момент начала обработки. Сначала выполняются записи с
`timestamp > updated`. Оставшиеся ожидающие записи также обрабатываются,
поскольку timestamp передаётся клиентом и может совпадать с отметкой
или быть старше неё. Флаг сохраняется и после перезапуска процесса.
Если очередь пуста, исполнитель ждёт N секунд. Сохранение Result и сброс
`processing` выполняются в одной транзакции. Журнал пишется в stdout.

Раздел варианта 13 на страницах 42–43 прямо ссылается на рисунок 26,
хотя под рисунком стоит номер варианта 12. Использована ссылка из задания
и соответствующие ER-диаграмме поля Command.timestamp и Result.

### Установка и запуск в PyCharm

1. Установите Python 3.12. Версия 3.15 несовместима с зафиксированным PonyORM.
2. Откройте корень репозитория как проект. В Settings → Project →
   Python Interpreter добавьте Virtualenv `.venv` на базе Python 3.12.
   Установите зависимости в терминале PyCharm:
   `python -m pip install -r practice_2/requirements.txt`.
3. Скачайте сборку FFmpeg для Windows через
   [страницу FFmpeg](https://ffmpeg.org/download.html). Нужны `libvorbis`,
   `libopus` и `libvpx-vp9`. Добавьте папку bin в PATH либо укажите
   `FFMPEG=C:\путь\к\ffmpeg.exe` в Environment variables у исполнителя,
   примеров и тестов.
4. В Run → Edit Configurations создайте три конфигурации Python.
   Для каждой выберите **Module name**, корень репозитория как
   **Working directory** и `.venv\Scripts\python.exe` как интерпретатор.

| Конфигурация | Module name | Parameters |
|---|---|---|
| Сервер | `practice_2.src.server` | `--queue-only` |
| Исполнитель | `practice_2.src.worker` | `1` |
| Два клиентских примера | `practice_2.src.examples` | `--async-api` |

Сервер и исполнитель используют `practice_2/data/sqlite/api.db`.
При явном `--database` укажите один и тот же путь в обеих конфигурациях.
Исполнитель принимает положительный N в секундах и необязательный
`--audio` для каталога результатов. Запускайте один исполнитель на базу.
Порт по умолчанию 8052. Если он занят, задайте одинаковое значение `--port`
у сервера и примеров. При штатной остановке используйте Ctrl+C в терминале.

### Сценарий защиты

1. Запустите сервер, затем клиент, оставив исполнитель выключенным.
   Сервер распечатает `Queued command`, клиент будет ждать.
   Запустите исполнитель и покажите `Started command` и `Saved result`.
   После первого результата клиент отправит второй пример. В консоли
   появятся статусы `done` и пути к двум OGG в `practice_2/data/audio`.
2. Покажите `ApiClient.command_run`. Он отправляет один XML-запрос создания
   и открывает одно SSE-соединение `GET /rest/api/v2.1/command-events/:key`
   с `Accept: text/event-stream` и `Accept-Language: en`. В потоке приходят
   события `pending`, затем запись Result как JSON. Если за 300 секунд
   результата нет, клиент получает событие `timeout` и поднимает TimeoutError.
3. Запустите `practice_2/tests/test_async_api.py` как unittest в PyCharm.
   Вручную сервер и исполнитель запускать не нужно. Тест поднимает HTTP-сервер
   на свободном порту и исполнитель для отдельной временной SQLite базы.
   Проверяются два реальных OGG, ошибка при отсутствующем файле, дубликат
   ключа и подписка на неизвестную команду.

Если задача остаётся в очереди, проверьте путь к базе и запуск исполнителя.
При `state=error` проверьте поле `failure` в результате, путь к WebM и FFmpeg.
Аргумент должен указывать на файл, доступный исполнителю. При запуске
с Windows используйте абсолютный путь к WebM.

### Файлы и покрытие

- Этап 1: `src/server.py` принимает задачи, `src/worker.py` читает очередь,
  `src/jobs.py` вызывает CLI, `src/sqlite_store.py` сохраняет итог атомарно.
- Этап 2: `src/server.py` отправляет SSE, `src/client.py` содержит
  `command_run`, `src/examples.py` демонстрирует два случая.
- Этап 3: `tests/test_async_api.py` проверяет HTTP, SSE, SQLite и FFmpeg,
  `.coveragerc-practice3` включает измерение ветвей для всего
  `practice_2.src` без проектных исключений.

`worker.run_worker` читает снимки очереди и определяет порядок выполнения.
`worker.run_command` запускает одну конвертацию и сохраняет её результат.
`worker.positive_seconds` проверяет интервал. `jobs.convert_command`
вызывает существующую CLI и формирует поля результата. `SQLiteStore.finish_pending`
записывает их вместе со сбросом флага. `ApiHandler.serve_events` проверяет
подписку, `write_events` читает состояние из базы, `send_event` записывает
кадр SSE. `ApiClient.wait_result` читает поток, а `command_run` сначала
создаёт задачу. `examples.demonstrate_api` запускает два входных примера.

Из корня репозитория:

```powershell
python -m unittest practice_2.tests.test_async_api -v
python -m coverage erase --rcfile=practice_2/.coveragerc-practice3
python -m coverage run --rcfile=practice_2/.coveragerc-practice3 -m unittest discover -s practice_2/tests -t .
python -m coverage combine --rcfile=practice_2/.coveragerc-practice3
python -m coverage report --rcfile=practice_2/.coveragerc-practice3
```

Итоговый [отчёт coverage](coverage-practice3.txt) получен полным запуском
29 тестов. Покрыты 703 из 703 строк и 198 из 198 ветвей.
