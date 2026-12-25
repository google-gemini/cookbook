# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Offline playback queue tests; no audio hardware or API credentials needed."""

import asyncio
from pathlib import Path
import runpy
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock


def load_audio_loop():
    """Load the example with its hardware and API initialization stubbed."""
    pyaudio = ModuleType("pyaudio")
    pyaudio.paInt16 = 8
    pyaudio.PyAudio = mock.Mock()
    google = ModuleType("google")
    google.genai = ModuleType("google.genai")
    google.genai.Client = mock.Mock()
    path = Path(__file__).resolve().parents[1] / "quickstarts/Get_started_LiveAPI_NativeAudio.py"
    with mock.patch.dict("sys.modules", {
        "pyaudio": pyaudio,
        "google": google,
        "google.genai": google.genai,
    }):
        return runpy.run_path(str(path))["AudioLoop"]


class NativeAudioTest(unittest.IsolatedAsyncioTestCase):

    async def run_turns(self, turns):
        loop = load_audio_loop()()
        loop.audio_in_queue = asyncio.Queue()
        turns = iter(turns)

        async def receive():
            try:
                responses = next(turns)
            except StopIteration:
                raise asyncio.CancelledError
            for response in responses:
                yield response

        loop.session = SimpleNamespace(receive=receive)
        with self.assertRaises(asyncio.CancelledError):
            await loop.receive_audio()
        audio = []
        while not loop.audio_in_queue.empty():
            audio.append(loop.audio_in_queue.get_nowait())
        return audio

    def response(self, data=None, interrupted=False, turn_complete=False):
        return SimpleNamespace(
            data=data,
            text=None,
            server_content=SimpleNamespace(
                interrupted=interrupted, turn_complete=turn_complete
            ),
        )

    async def test_normal_completion_preserves_queued_audio(self):
        audio = await self.run_turns([
            [self.response(b"first"), self.response(b"last"),
             self.response(turn_complete=True)],
        ])
        self.assertEqual(audio, [b"first", b"last"])

    async def test_interruption_discards_old_audio_but_preserves_next_turn(self):
        audio = await self.run_turns([
            [self.response(b"old"), self.response(interrupted=True),
             self.response(turn_complete=True)],
            [self.response(b"new"), self.response(turn_complete=True)],
        ])
        self.assertEqual(audio, [b"new"])

    async def test_interruption_discards_queued_audio(self):
        audio = await self.run_turns([
            [self.response(b"old"), self.response(interrupted=True)],
        ])
        self.assertEqual(audio, [])

    async def test_response_without_server_content_preserves_audio(self):
        audio = await self.run_turns([
            [self.response(b"audio"),
             SimpleNamespace(data=None, text=None, server_content=None)],
        ])
        self.assertEqual(audio, [b"audio"])


if __name__ == "__main__":
    unittest.main()
