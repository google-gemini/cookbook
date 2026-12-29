# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Offline checks for the CLI and notebook Live Translate receivers."""

import ast
import asyncio
import contextlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load_receiver(path, namespace):
    """Load only the receiver, without SDK, audio devices, or notebook setup."""
    if path.suffix == ".ipynb":
        notebook = json.loads(path.read_text())
        source = next(
            "".join(cell["source"])
            for cell in notebook["cells"]
            if "async def run_audio_translation(" in "".join(cell["source"])
        )
    else:
        source = path.read_text()
    function = next(
        node for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "receive_responses"
    )
    module = ast.Module(body=[function], type_ignores=[])
    exec(compile(module, str(path), "exec"), namespace)
    return namespace["receive_responses"]


class Session:
    """Like the SDK, each receive iterator yields just one complete turn."""

    def __init__(self):
        self.calls = 0

    async def receive(self):
        self.calls += 1
        if self.calls > 2:
            await asyncio.Event().wait()
        number = self.calls
        content = SimpleNamespace(
            model_turn=SimpleNamespace(parts=[SimpleNamespace(
                inline_data=SimpleNamespace(data=bytes([number, 0]))
            )]),
            input_transcription=SimpleNamespace(text=f"source {number}", language_code="en"),
            output_transcription=SimpleNamespace(text=f"translation {number}", language_code="es"),
            turn_complete=True,
        )
        yield SimpleNamespace(server_content=content)


class ReceiveResponsesTest(unittest.IsolatedAsyncioTestCase):

    async def test_receives_audio_and_transcripts_after_first_turn(self):
        for suffix in (".py", ".ipynb"):
            with self.subTest(suffix=suffix):
                session = Session()
                output = asyncio.Queue()
                wav = io.BytesIO()
                namespace = {
                    "asyncio": asyncio,
                    "session": session,
                    "wav": SimpleNamespace(writeframes=wav.write),
                }
                path = ROOT / "quickstarts" / f"Get_started_LiveTranslate{suffix}"
                receiver = load_receiver(path, namespace)
                coroutine = receiver(session, output) if suffix == ".py" else receiver()
                transcript = io.StringIO()
                with contextlib.redirect_stdout(transcript):
                    task = asyncio.create_task(coroutine)
                    try:
                        # Both prepared turns yield immediately; the third blocks.
                        await asyncio.sleep(0)
                        self.assertFalse(task.done(), "Receiver stopped after one turn")
                        self.assertEqual(session.calls, 3)
                        if suffix == ".py":
                            self.assertEqual(output.get_nowait(), b"\x01\x00")
                            self.assertEqual(output.get_nowait(), b"\x02\x00")
                            self.assertTrue(output.empty())
                        else:
                            self.assertEqual(wav.getvalue(), b"\x01\x00\x02\x00")
                        for number in (1, 2):
                            self.assertIn(f"[Source (en)] source {number}", transcript.getvalue())
                            self.assertIn(f"[Translation (es)] translation {number}", transcript.getvalue())
                    finally:
                        task.cancel()
                        await task


if __name__ == "__main__":
    unittest.main()
