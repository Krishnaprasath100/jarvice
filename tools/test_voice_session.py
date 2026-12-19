"""Local voice regression checks. No audio hardware, cloud calls or saved settings."""
import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import numpy as np

import main


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ui = Mock(muted=False)
        for target in ("main.discover_actions", "main.discover_plugins",
                       "core.tasks.desktop.attach", "core.routines.desktop.attach",
                       "main.inputlock.attach", "main.inputlock.on_release",
                       "main.get_push_to_talk_enabled", "main.get_wake_word_enabled"):
            stub = self.enterContext(patch(target))
            if target == "main.get_push_to_talk_enabled":
                stub.return_value = False
            if target == "main.get_wake_word_enabled":
                stub.return_value = True
        self.j = main.JarvisLive(self.ui)

    async def test_idle_close_waits_for_local_wake_then_reconnects_once(self):
        j = self.j
        opened = []
        send = AsyncMock()
        standby = asyncio.Event()
        connected = asyncio.Event()
        original_wait = j._wait_for_wake

        async def wait():
            standby.set()
            await original_wait()

        @asynccontextmanager
        async def session(*args):
            opened.append(Mock(send_client_content=send))
            yield opened[-1]

        async def receive():
            if len(opened) == 1:
                raise RuntimeError("1008 Session closed due to client inactivity.")
            connected.set()
            await asyncio.Future()

        j._open_session = session
        j._receive_audio = receive
        j._wait_for_wake = wait
        j._build_config = Mock()
        j._resolve_engine_caps = Mock(return_value=None)
        j._ensure_wake_detector = Mock(return_value=True)
        j._platform_notes_shown = True
        j._run_microphone = AsyncMock()
        j._run_speaker = AsyncMock()
        j._run_system_monitor = AsyncMock()
        with patch("main._gemini_usable", return_value=True), \
             patch("main.audio_devices.prefetch"), patch("main.confirm_gate.bind"), \
             patch("main.set_trim_notifier"), \
             patch("dashboard.server.DashboardServer", side_effect=ImportError):
            runner = asyncio.create_task(j.run())
            try:
                await asyncio.wait_for(standby.wait(), 3)
                self.assertIsNone(j.session)
                self.assertEqual(len(opened), 1)
                self.ui.on_wake_manual()
                await j._send_text("Hello")
                await asyncio.wait_for(connected.wait(), 2)
                self.assertEqual(len(opened), 2)
                send.assert_awaited_once_with(
                    turns={"role": "user", "parts": [{"text": "Hello"}]}, turn_complete=True)
                self.assertTrue(j._awake)
                j._run_microphone.assert_awaited_once()
            finally:
                runner.cancel()
                await asyncio.gather(runner, return_exceptions=True)

    async def test_sleep_and_mute_gate_and_bounded_mic_queue(self):
        j = self.j
        j._wake_detector = Mock()
        j.out_queue = asyncio.Queue(maxsize=1)
        j.session = Mock()
        frame = np.full((1024, 1), 3000, dtype=np.int16)
        with patch("main.get_input_device", return_value=""), \
             patch("main.sd.InputStream", return_value=MagicMock(active=True)) as stream:
            task = asyncio.create_task(j._listen_audio())
            await asyncio.sleep(0)
            try:
                callback = stream.call_args.kwargs["callback"]
                callback(frame, 1024, None, None)
                self.ui.muted = True
                callback(frame, 1024, None, None)
                await asyncio.sleep(0)
                j._wake_detector.feed.assert_called_once()
                self.assertTrue(j.out_queue.empty())
                self.ui.muted = False
                j.wake()
                for _ in range(3):
                    callback(frame, 1024, None, None)
                await asyncio.sleep(0)
                self.assertEqual(j.out_queue.qsize(), 1)
                self.assertEqual(j.out_queue.get_nowait()["data"], frame.tobytes())
                self.assertFalse(j._wake_ack_pending)
            finally:
                j._mic_restart.set()
                await task

    async def test_wake_acknowledges_once_and_stop_while_idle_keeps_next_reply(self):
        j = self.j
        j.session = Mock()
        j.plugin_say = Mock()
        j._on_wake_detected()
        j._last_user_speech -= 2
        watcher = asyncio.create_task(j._run_sleep_watch())
        try:
            await asyncio.sleep(0.5)
            j.plugin_say.assert_called_once()
            self.assertFalse(j._wake_ack_pending)
            j.interrupt()
            self.assertFalse(j._interrupted)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)

    async def test_device_failure_does_not_end_voice_session(self):
        for method, worker in (("_listen_audio", self.j._run_microphone),
                               ("_play_audio", self.j._run_speaker)):
            self.ui.reset_mock()
            self.j.audio_in_queue = asyncio.Queue()
            with patch.object(self.j, method, side_effect=OSError("unplugged")):
                task = asyncio.create_task(worker())
                try:
                    await asyncio.sleep(0)
                    self.assertFalse(task.done())
                    self.assertIn("unplugged", self.ui.write_log.call_args.args[0])
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
