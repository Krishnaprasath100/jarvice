"""Run with python -m unittest tools.test_android_hud. No microphone or network."""
import os
import threading
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from core.android_avatar import AndroidAvatar
from core.spiderman_avatar import SpiderMan3DAvatar
from core.studio_avatar import StudioAvatar
from core.plush_avatar import PlushAvatar
from core.avatar import HoloAvatar
from core.avatar_mesh import get_head_mesh
from core.focus import FocusTimer
from core.study import arithmetic, grade_choice
from gui.look import LOOK
from gui.window import MainWindow
from memory import config_manager
from plugins import focus_timer, study_quiz
from ui import JarvisUI


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.timer = FocusTimer(lambda: self.now)

    def test_pause_at_start_and_delayed_poll(self):
        self.timer.command("start", 2, 1)
        self.timer.command("pause")
        self.now = 201
        self.assertEqual(self.timer.poll()[0].remaining, 120)
        self.timer.command("resume")
        self.now += 125
        view, messages = self.timer.poll()
        self.assertEqual((view.phase, view.remaining), ("Break", 55))
        self.assertEqual(len(messages), 1)
        self.assertEqual(self.timer.poll()[1], [])
        self.now += 55
        self.assertIsNone(self.timer.poll()[0])

    def test_double_start_bad_values_and_no_break(self):
        for invalid in (0, -1, 1.5, "nan", True, None, 181):
            self.timer.command("start", invalid)
            self.assertIsNone(self.timer.poll()[0])
        self.timer.command("start", 1, 0)
        self.timer.command("start", 99)
        self.now = 60
        view, messages = self.timer.poll()
        self.assertIsNone(view)
        self.assertEqual(len(messages), 1)

    def test_voice_timer(self):
        with patch.object(focus_timer, "timer", self.timer):
            self.assertIn("Started", focus_timer.run({"action": "start"}))
            self.assertIn("paused", focus_timer.run({"action": "pause"}))
            self.assertIn("cancelled", focus_timer.run({"action": "cancel"}))
            self.assertIsNone(self.timer.poll()[0])
            self.assertIsInstance(focus_timer.run(None), str)


class StudyTests(unittest.TestCase):
    def test_question_choices(self):
        for q in arithmetic(50):
            self.assertEqual(len(set(q["options"])), 4)
            self.assertEqual(sum(grade_choice(q, o) for o in q["options"]), 1)

    def test_invalid_quiz_is_never_displayed(self):
        ui = Mock()
        for options in (["a", "a"], ["b", "c"], [None], [], "a"):
            request = {"questions": [{"question": "Choose", "options": options, "answer": "a"}]}
            self.assertIsInstance(study_quiz.run(request, ui), str)
        ui.show_quiz.assert_not_called()
        self.assertIsInstance(study_quiz.run({}), str)


class HudTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        for mock in (patch.dict(LOOK, face_model="android", boot=False),
                     patch.object(config_manager, "load_api_keys", return_value={}),
                     patch("gui.window._read_full_config", return_value={}),
                     patch.object(MainWindow, "_check_config", return_value=True),
                     patch.object(MainWindow, "_warm_wake_state"),
                     patch.object(MainWindow, "_check_autostart", return_value=False),
                     patch.object(MainWindow, "_update_metrics"),
                     patch.object(MainWindow, "_poll_apps"),
                     patch("gui.window.focus_timer", FocusTimer())):
            mock.start()
            cls.addClassCleanup(mock.stop)
        cls.w = MainWindow("")
        cls.w.hud._tmr.stop()
        cls.w.show()
        cls.app.processEvents()
        cls.addClassCleanup(cls.w.hide)

    def send(self, command):
        self.w._input.setText(command)
        self.w._send()

    def test_face_settings_and_fallback(self):
        hud = self.w.hud
        self.assertEqual(hud.hud_style, "face")
        self.assertIsInstance(hud._avatar, AndroidAvatar)
        with patch("core.android_avatar.AndroidAvatar", side_effect=RuntimeError("test")):
            hud.load_face()
            self.assertIs(type(hud._avatar), HoloAvatar)
        hud.load_face()
        self.assertIsInstance(hud._avatar, AndroidAvatar)
        self.assertFalse(hud.grab().isNull())

    def test_mask_settings_and_live_switch(self):
        from PyQt6.QtWidgets import QPushButton
        from gui.look import AppearanceOverlay

        with patch.object(config_manager, "load_api_keys",
                          return_value={"ui_look": {"face_model": "spiderman3d"}}):
            self.assertEqual(config_manager.get_ui_look()["face_model"], "spiderman3d")
        hud = self.w.hud
        self.addCleanup(hud.load_face)
        with patch.dict(LOOK, face_model="android"), patch("gui.look.save_ui_look") as save:
            panel = AppearanceOverlay("core", "#00ffff")
            panel.look_changed.connect(self.w._on_look_changed)
            panel.centre_picked.connect(picked := Mock())
            button = next(b for b in panel.findChildren(QPushButton) if b.text() == "SPIDER-MAN")
            button.click()
            picked.assert_called_once_with("face")
            self.assertEqual(save.call_args.args[0]["face_model"], "spiderman3d")
            self.assertIsInstance(hud._avatar, SpiderMan3DAvatar)
            self.assertFalse(hud.grab().isNull())
            self.assertIsInstance(hud._avatar, SpiderMan3DAvatar)
            with patch("core.spiderman_avatar.SpiderMan3DAvatar", side_effect=RuntimeError("test")):
                hud.load_face()
            self.assertIs(type(hud._avatar), HoloAvatar)

    def test_mask_tracking_speech_and_still_mode(self):
        av = SpiderMan3DAvatar()
        av.set_view(1, (1, 0))
        for _ in range(7):
            av.step(.06, 0, state="LISTENING")
        self.assertGreater(av._yaw, .2)
        av.glance(-1, -1)
        for _ in range(7):
            av.step(.06, .8, speaking=True, v_seq=[(.8, 1, 0)])
        self.assertLess(av._yaw, -.15)
        self.assertGreater(av._mouth, .4)
        av.set_view(0, (1, 1))
        for _ in range(10):
            av.step(.06, .8, speaking=True, muted=True, v_seq=[])
        self.assertEqual((av._yaw, av._pitch, av._mouth), (0, 0, 0))

    def test_conversation_and_activity_tabs(self):
        w = self.w
        w._chat_tab.click()
        w._log.append_log("SYS: Connected.")
        self.assertIn("•", w._activity_tab.text())
        w._activity_tab.click()
        self.assertIs(w._feed.currentWidget(), w._activity)
        self.assertEqual(w._activity_tab.text(), "Activity")
        w._log.append_log("Jarvis: Hello")
        self.assertIn("•", w._chat_tab.text())
        w._chat_tab.click()
        self.assertIs(w._feed.currentWidget(), w._log)
        self.assertEqual(w._chat_tab.text(), "Conversation")
        from PyQt6.QtTest import QSignalSpy
        messages = QSignalSpy(w._log.message)
        w._log.append_log("SYS: Connected.")
        self.assertEqual(len(messages), 0)
        self.send("/focus status")
        self.assertEqual(len(messages), 1)

    def test_sleep_shows_wake_and_keeps_draft(self):
        w = self.w
        self.addCleanup(w._input.clear)
        self.addCleanup(w._apply_state, "LISTENING")
        state = {"ready": True, "enabled": True, "awake": False}
        with patch.object(w, "wake_get_state", return_value=state), \
             patch.object(w, "on_wake_manual", side_effect=lambda: state.update(awake=True)), \
             patch.object(w, "on_text_command") as remote:
            w._apply_state("SLEEPING")
            self.assertFalse(w._wake_now.isHidden())
            self.assertTrue(w._interrupt_btn.isHidden())
            self.send("test message")
            remote.assert_not_called()
            self.assertEqual(w._input.text(), "test message")
            w._wake_now.click()
            self.assertTrue(w._wake_now.isHidden())
            self.assertFalse(w._interrupt_btn.isHidden())
            self.assertEqual(w._input.text(), "test message")

    def test_plush_default_layout_and_render(self):
        w = self.w
        hud = w.hud
        self.addCleanup(hud.load_face)
        self.addCleanup(w.resize, w.size())
        self.addCleanup(w._show_apps, [])
        defaults = config_manager.get_ui_look()
        self.assertEqual((defaults["face_model"], defaults["panels"]), ("plush", "classic"))
        with patch.dict(LOOK, defaults):
            hud.load_face()
            self.assertIsInstance(hud._avatar, PlushAvatar)
            self.addCleanup(w._overview.setChecked, w._overview.isChecked())
            w._overview.setChecked(True)
            self.assertFalse(w._left_panel.isHidden())
            w._show_apps([(name, False) for name in "ABCDEF"])
            for width, height in ((820, 580), (980, 700), (1280, 900), (1440, 1024)):
                w.resize(width, height)
                # Each level of the nested splitters posts its own layout request.
                for _ in range(6):
                    self.app.processEvents()
                self.assertEqual(w.width(), width)
                self.assertGreater(w._feed.height(), 50)
                self.assertLessEqual(w.minimumSizeHint().height(), height)
                self.assertGreater(w._tasks_stack.height(), 15)
                self.assertGreater(hud.width(), 240)
                self.assertFalse(w.grab().isNull())
                self.assertIsInstance(hud._avatar, PlushAvatar)
            hud._avatar.set_view(1., (.8, -.6))
            before = hud.grab().toImage()
            for _ in range(6):
                hud._avatar.step(.05, .9, speaking=True)
            self.assertNotEqual(before, hud.grab().toImage())
            av = hud._avatar
            self.assertGreater(av._yaw, 0.)
            av.set_view(0., (1., 1.))
            av.step(.05, 0., speaking=False)
            self.assertEqual((av._yaw, av._pitch, av._breath, av._swing), (0.,)*4)
            av._blink = 0.
            open_eyes = hud.grab().toImage()
            av._blink = 1.
            self.assertNotEqual(open_eyes, hud.grab().toImage())
            LOOK["face_model"] = "studio"
            hud.load_face()
            self.assertIsInstance(hud._avatar, StudioAvatar)
            self.assertFalse(hud.grab().isNull())
            with patch("core.studio_avatar.StudioAvatar", side_effect=RuntimeError("test")):
                hud.load_face()
            self.assertIs(type(hud._avatar), HoloAvatar)

    def test_composer_search_draft_and_attachment(self):
        w = self.w
        self.addCleanup(w._input.clear)
        self.addCleanup(w._search.hide)
        with patch.object(w, "on_text_command") as remote:
            w._input.setText("a reading tracker")
            w._insert_shortcut("/build ")
            self.assertEqual(w._input.text(), "/build a reading tracker")
            w._log.append_log("You: test search phrase")
            w._search_session()
            w._search.setText("search phrase")
            w._search.returnPressed.emit()
            self.assertIn("test search phrase", w._content_display.toPlainText())
            self.assertEqual(w._input.text(), "/build a reading tracker")
            remote.assert_not_called()
        with patch.object(w, "on_text_command", None):
            w._drop_zone._set_file(__file__)
            self.assertFalse(w._file_hint.isHidden())
            w._drop_zone.clear_file()
            self.assertTrue(w._file_hint.isHidden())
            self.assertIsNone(w._current_file)

    def test_mask_shutters_and_material(self):
        av = SpiderMan3DAvatar()
        def render(tint):
            image = QImage(300, 360, QImage.Format.Format_RGB32)
            image.fill(QColor("black"))
            painter = QPainter(image)
            try:
                av.paint(painter, 150, 160, 140, QColor(tint), QColor("cyan"))
            finally:
                painter.end()
            return image

        opened = render("cyan")
        crown = opened.pixelColor(160, 70)
        self.assertGreater(crown.red(), crown.blue())
        av._blink_at = 0
        av.step(.08, 0)
        closed = render("cyan")
        self.assertGreater(opened.pixelColor(210, 145).green(), 125)
        self.assertLess(closed.pixelColor(210, 145).green(), 90)
        self.assertNotEqual(closed, render("orange"))
        for _ in range(3):
            av.step(.06, 0)
        self.assertEqual(av._blink, 0.)

    def test_turn_speech_blink_and_theme(self):
        mesh = get_head_mesh()
        original = mesh["verts"].copy()
        av = AndroidAvatar()
        av.set_view(1, (.85, -.4))
        av.step(.05, .9, speaking=True, v_seq=[(.9, 1, 0)], v_open=1)
        self.assertGreater(av._mouth, .3)
        self.assertGreater(av._yaw, .1)
        def frame(color):
            image = QImage(380, 480, QImage.Format.Format_ARGB32)
            bg = QColor("black")
            image.fill(bg)
            painter = QPainter(image)
            try:
                av.paint(painter, 190, 210, 170, QColor(color), QColor(color), bg)
            finally:
                painter.end()
            return image

        cyan = frame("cyan")
        self.assertNotEqual(cyan.pixelColor(190, 220), QColor("black"))
        av._blink = 1
        self.assertNotEqual(cyan, frame("cyan"))
        self.assertNotEqual(cyan, frame("orange"))
        av.set_view(0, (1, 1))
        for _ in range(10):
            av.step(.06, .8, muted=True, speaking=True)
        self.assertEqual((av._yaw, av._pitch, av._mouth), (0, 0, 0))
        self.assertTrue((mesh["verts"] == original).all())

    def test_commands_are_local(self):
        w = self.w
        with patch.object(w, "on_text_command") as remote:
            w._log.append_log("SYS: hidden detail")
            w._log.append_log("You: find my Detail")
            self.send("/find detail")
            results = w._content_display.toPlainText()
            self.assertIn("find my Detail", results)
            self.assertNotIn("hidden", results)
            self.send("/focus 15 3")
            self.assertGreater(w.hud.focus_countdown.remaining, 890)
            self.send("/focus cancel")
            self.assertIsNone(w.hud.focus_countdown)
            self.send("/practice")
            for i in range(5):
                q = w._quiz["questions"][i]
                w._quiz_submit(q["answer"] if i else "wrong")
                w._quiz_next()
            self.send("/retry")
            self.assertEqual(len(w._quiz["questions"]), 1)
            w._quiz_submit(w._quiz["questions"][0]["answer"])
            w._quiz_next()
            self.assertIsNone(w._retry_quiz)
            remote.assert_not_called()

    def test_quiz_tool_hands_off_to_ui_thread(self):
        player = JarvisUI.__new__(JarvisUI)
        player._win = self.w
        worker = threading.Thread(target=study_quiz.run, args=(
            {"topic": "Numbers", "questions": arithmetic(2)}, player))
        worker.start()
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.app.processEvents()
        self.assertEqual(self.w._quiz["topic"], "Numbers")
        self.w._quiz_submit(self.w._quiz["questions"][0]["answer"])
        self.assertTrue(self.w._quiz["results"][0]["correct"])
        self.w._hide_quiz()


if __name__ == "__main__":
    unittest.main()
