"""Утилита преобразования звуковой дорожки WebM в OGG Vorbis."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path


TASK_TIMEOUT = 120


def find_ffmpeg() -> str:
    """Найти FFmpeg в настройке FFMPEG, PATH или локальной установке."""
    executable = shutil.which(os.environ.get("FFMPEG", "ffmpeg"))
    if executable:
        return executable
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/ffmpeg"
    for candidate in local.glob("*/bin/ffmpeg.exe"):
        return str(candidate)
    raise FileNotFoundError("Install FFmpeg or set the FFMPEG variable")


def extract_audio(source: Path, destination: Path) -> Path:
    """Извлечь первую звуковую дорожку, заменив файл назначения."""
    if source.suffix.lower() != ".webm":
        raise ValueError("The input file must have the .webm extension")
    if destination.suffix.lower() != ".ogg":
        raise ValueError("The output file must have the .ogg extension")
    if not source.is_file():
        raise FileNotFoundError(str(source))
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        find_ffmpeg(), "-nostdin", "-y", "-v", "error",
        "-i", str(source), "-map", "0:a:0", "-vn",
        "-c:a", "libvorbis", str(destination),
    ]
    result = subprocess.run(
        command, capture_output=True, text=True, timeout=TASK_TIMEOUT,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip())
    return destination


def main() -> None:
    """Прочитать пути из аргументов и запустить преобразование."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    try:
        output = extract_audio(arguments.input, arguments.output)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, str(error) + "\n")
    print(output.resolve())


if __name__ == "__main__":
    main()
