"""Создание пяти WebM-примеров и демонстрация извлечения звука."""

import argparse
import asyncio
import json
import subprocess
import time
from pathlib import Path

from practice_2.src.client import ApiClient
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


def demo_keys(client: ApiClient) -> tuple[int, int]:
    agents = client.agent_dump()
    agent_keys = set()
    command_keys = set()
    for agent in agents:
        key = agent["key"]
        agent_keys.add(key)
        for command in client.command_dump(key):
            command_keys.add(command["key"])
    agent_key = 1
    while agent_key in agent_keys:
        agent_key += 1
    command_key = 1
    while command_key in command_keys or command_key + 1 in command_keys:
        command_key += 1
    return agent_key, command_key


async def demonstrate_api(cases: list, port: int) -> None:
    client = ApiClient(port=port)
    agent, command_key = await asyncio.to_thread(demo_keys, client)
    timestamp = int(time.time())
    await asyncio.to_thread(client.agent_add, agent, timestamp)
    for index, case in enumerate(cases[:2]):
        source = generate_example(case, ROOT / "data/examples")
        result = await client.command_run(
            command_key + index, timestamp=timestamp, agent=agent,
            argument=str(source), description=source.name,
            tags="demo", processing=0,
        )
        print(source.name, result["state"], result["output"], flush=True)
        if result["state"] == "error":
            raise RuntimeError(result["failure"])


def main() -> None:
    """Показать преобразование пяти файлов из examples/cases.json."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async-api", action="store_true")
    parser.add_argument("--port", type=int, default=8052)
    arguments = parser.parse_args()
    cases = json.loads((ROOT / "examples/cases.json").read_text("utf-8"))
    if arguments.async_api:
        asyncio.run(demonstrate_api(cases, arguments.port))
        return
    for case in cases:
        source = generate_example(case, ROOT / "data/examples")
        output = source.with_suffix(".ogg")
        extract_audio(source, output)
        print(source.name, "->", output.name, output.stat().st_size)


if __name__ == "__main__":
    main()
