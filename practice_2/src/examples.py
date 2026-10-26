"""Создание пяти WebM-примеров и демонстрация извлечения звука."""

import json
import subprocess
from pathlib import Path

from practice_2.src.cli import extract_audio, find_ffmpeg


ROOT = Path(__file__).resolve().parents[1]


def generate_example(case: dict, folder: Path) -> Path:
    """Создать короткое видео с цветным кадром и звуковым тоном."""
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / (case["name"] + ".webm")
    tone = "sine=frequency=" + str(case["frequency"])
    command = [
        find_ffmpeg(), "-nostdin", "-y", "-v", "error",
        "-f", "lavfi", "-i", "color=c=blue:s=160x120:r=10",
        "-f", "lavfi", "-i", tone, "-t", str(case["duration"]),
        "-c:v", "libvpx-vp9", "-c:a", "libopus", str(source),
    ]
    subprocess.run(command, check=True, capture_output=True, timeout=30)
    return source


def main() -> None:
    """Показать преобразование пяти файлов из examples/cases.json."""
    cases = json.loads((ROOT / "examples/cases.json").read_text("utf-8"))
    for case in cases:
        source = generate_example(case, ROOT / "data/examples")
        output = source.with_suffix(".ogg")
        extract_audio(source, output)
        print(source.name, "->", output.name, output.stat().st_size)


if __name__ == "__main__":
    main()
