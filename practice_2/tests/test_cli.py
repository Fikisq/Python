"""Проверки конвертации на пяти воспроизводимых входных файлах."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from practice_2.src.cli import extract_audio, find_ffmpeg
from practice_2.src.examples import ROOT, generate_example


class AudioTests(unittest.TestCase):
    def test_five_examples(self) -> None:
        cases = json.loads(
            (ROOT / "examples/cases.json").read_text("utf-8"),
        )
        with tempfile.TemporaryDirectory() as folder:
            for case in cases:
                with self.subTest(name=case["name"]):
                    source = generate_example(case, Path(folder))
                    output = extract_audio(source, source.with_suffix(".ogg"))
                    self.assertTrue(output.read_bytes().startswith(b"OggS"))
                    self.assertIn(b"vorbis", output.read_bytes())
                    subprocess.run([
                        find_ffmpeg(), "-v", "error", "-i", str(output),
                        "-f", "null", "-",
                    ], check=True, capture_output=True, timeout=30)

    def test_invalid_input(self) -> None:
        with self.assertRaises(ValueError):
            extract_audio(Path("file.mp4"), Path("file.ogg"))
        with self.assertRaises(ValueError):
            extract_audio(Path("file.webm"), Path("file.mp3"))
        with self.assertRaises(FileNotFoundError):
            extract_audio(Path("missing.webm"), Path("file.ogg"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
