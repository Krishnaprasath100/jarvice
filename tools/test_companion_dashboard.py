"""Local dashboard checks with no listening socket, microphone or saved credentials."""
import io
import unittest

from fastapi.testclient import TestClient
from PIL import Image

from dashboard.server import DashboardServer


class CompanionDashboardTests(unittest.TestCase):
    def setUp(self):
        self.server = DashboardServer()
        self.client = TestClient(self.server.app)
        self.addCleanup(self.client.close)

    def test_manual_pairing_length_matches_server(self):
        key = self.server.new_key()
        html = self.client.get("/login").text
        self.assertIn(f'maxlength="{len(key)}"', html)
        self.assertIn("inp.value.length === inp.maxLength", html)
        result = self.client.post("/login", json={"pin": key})
        self.assertTrue(result.json()["ok"])
        self.assertNotIn(key, self.server._pending_keys)

    def test_animated_and_reduced_motion_images(self):
        for page in ("/login", "/"):
            html = self.client.get(page).text
            self.assertRegex(html, r'prefers-reduced-motion: reduce\)" srcset="/companion-still.webp"')
            self.assertIn('src="/companion.webp"', html)
        for path, animated in (("/companion.webp", True), ("/companion-still.webp", False)):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["content-type"], "image/webp")
            with Image.open(io.BytesIO(response.content)) as frame:
                self.assertEqual(frame.size, (256, 300))
                self.assertEqual(frame.is_animated, animated)
