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
