"""Offline checks for idea routing, generation, repair and local previews."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import Mock, patch

from actions import dev_agent
from core import antigravity, product_builder as builder, project_checks
from core.project_preview import serve


def bundle(script="app.js", broken=False):
    source = """const input = document.querySelector('input');
const list = document.querySelector('output');
const response = await fetch('./api/state');
list.textContent = (await response.json()).book || 'Empty';
document.querySelector('button').onclick = async () => {
  await fetch('./api/state', {method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({book:input.value})});
  list.textContent = input.value;
};"""
    if broken:
        source = "throw Error('broken submit');"
    if script == "app.ts":
        source = "const language: string = 'ts';\n" + source
    return f"""<<<index.html>>>
<!doctype html><html><head><title>Book list</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="./style.css"></head>
<body><h1>Books</h1><input data-test="title">
<button data-test="save">Save</button><output data-test="books"></output>
<script type="module" src="./app.js"></script></body></html>
<<<style.css>>>
body {{color: navy}} output {{display:block}}
<<<{script}>>>
{source}
<<<checks.json>>>
[["fill","title","Tea"],["click","save",""],["expect","books","Tea"],
 ["reload","",""],["expect","books","Tea"]]"""


class ProductBuilderTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        root = patch.object(builder, "get_storage_root", return_value=self.root)
        root.start()
        self.addCleanup(root.stop)

    def test_target_and_collisions(self):
        self.assertEqual(builder.target_for("Create a landing page for art"), "website")
        self.assertEqual(builder.target_for("Budget tracker app"), "app")
        self.assertEqual(builder.target_for("Create a library in Rust"), "other")
        self.assertEqual(builder.target_for("Book notes", "app"), "app")
        first = builder._project_dir("../NUL")
        second = builder._project_dir("../NUL")
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, self.root / "projects")

    def test_editor_receives_only_project_and_prompt_paths(self):
        with patch.object(antigravity, "executable", return_value="Antigravity IDE.exe"), \
             patch("core.permissions.is_tool_allowed", return_value=True), \
             patch("core.antigravity.subprocess.Popen") as start:
            start.return_value.wait.return_value = 0
            message = antigravity.open_workspace(self.root)
            self.assertIn("Sent", message)
            self.assertEqual(start.call_args.args[0], [
                "Antigravity IDE.exe", "--new-window", str(self.root), str(self.root / "PROMPT.md")])
            start.return_value.wait.return_value = 1
            self.assertIn("exited", antigravity.open_workspace(self.root))

    def test_website_uses_javascript_and_generated_prompt(self):
        with patch.object(builder, "_ask", side_effect=['{"name":"Books"}', bundle()]) as ask, \
             patch.object(builder, "open_workspace", return_value="IDE unavailable"), \
             patch.object(project_checks, "verify") as verify, \
             patch.object(project_checks, "show", return_value="http://127.0.0.1/") as show:
            builder.build("A website for readers", "website", "", "", "", Mock(), Mock())
            folder = self.root / "projects" / "books"
            self.assertIn("modern JavaScript", ask.call_args.args[0])
            self.assertFalse((folder / "app.ts").exists())
            self.assertEqual(ask.call_args.args[0], (folder / "PROMPT.md").read_text(encoding="utf-8"))
            verify.assert_called_once()
            show.assert_called_once_with(folder)

    def test_parser_rejects_extra_paths_and_executable_tests(self):
        for bad in (bundle() + "\n<<<../evil.py>>>\npass",
                    bundle().replace('"click"', '"eval"'),
                    bundle().replace('"save"', '"#arbitrary"')):
            with self.assertRaises(ValueError):
                builder._parse(bad, "app.js")

    def test_private_server_and_persistence(self):
        files, _ = builder._parse(bundle(), "app.js")
        for name, content in files.items():
            (self.root / name).write_text(content, encoding="utf-8")
        with serve(self.root) as url:
            for path in ("../state.sqlite3", "PROMPT.md", "checks.json", "%2e%2e"):
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(url+path, timeout=3)
            address = url+"api/state"
            request = urllib.request.Request(address, b'{"book":"Tea"}', method="POST")
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(request, timeout=3)
            request.add_header("Origin", url.rsplit("/", 2)[0])
            with urllib.request.urlopen(request, timeout=3) as response:
                self.assertEqual(response.status, 200)
        with serve(self.root) as url:
            with urllib.request.urlopen(url+"api/state", timeout=3) as response:
                self.assertEqual(json.load(response), {"book": "Tea"})

    def test_failed_checks_never_launch_preview(self):
        with patch.object(builder, "_ask", side_effect=['{"name":"Books"}']+[bundle()]*3), \
             patch.object(builder, "open_workspace"), \
             patch.object(project_checks, "verify", side_effect=ValueError("broken")) as check, \
             patch.object(project_checks, "show") as show:
            with self.assertRaisesRegex(RuntimeError, "two repairs"):
                builder.build("Reading", "website", "", "js", "", Mock(), Mock())
            self.assertEqual(check.call_count, 3)
            show.assert_not_called()

    def test_missing_model_is_not_a_success(self):
        with patch.object(builder.gemini, "call", return_value=None), \
             patch.object(builder, "open_workspace"), patch.object(project_checks, "show") as show:
            with self.assertRaisesRegex(RuntimeError, "no source"):
                builder.build("Storefront", "website", "", "", "", Mock(), Mock())
            show.assert_not_called()

    def test_typed_build_without_live_session(self):
        from main import JarvisLive
        assistant = JarvisLive.__new__(JarvisLive)
        assistant._wake_enabled = False
        assistant.ui = Mock()
        assistant._action_registry = Mock()
        assistant._action_registry.run.return_value = "[STARTED]"
        assistant._on_text_command("/build a personal finance tracker")
        name, args, _ = assistant._action_registry.run.call_args.args
        self.assertEqual(name, "dev_agent")
        self.assertEqual(args["target"], "app")
        self.assertEqual(args["mode"], "build")

    def test_voice_build_with_browser_and_repair(self):
        done = threading.Event()
        models = ['{"name":"Books","interactive":true}', bundle("app.ts", True), bundle("app.ts")]
        with patch.object(builder, "_ask", side_effect=models) as ask, \
             patch.object(builder, "open_workspace") as editor, \
             patch.object(project_checks, "show", return_value="http://127.0.0.1/") as show:
            editor.return_value = "Editor requested"
            result = dev_agent.dev_agent({"description":"Reading list app","mode":"build"},
                                         player=Mock(), speak=lambda _: done.set())
            self.assertIn("[STARTED]", result)
            self.assertTrue(done.wait(55))
            state = dev_agent._job_snapshot()
            self.assertEqual(state["status"], "done", state["result"])
            folder = self.root / "projects" / "books"
            editor.assert_called_once_with(folder)
            show.assert_called_once_with(folder)
            self.assertIn("broken submit", ask.call_args.args[0])
            self.assertIn("Reading list", (folder / "PROMPT.md").read_text(encoding="utf-8"))
            self.assertNotIn(": string", (folder / "app.js").read_text(encoding="utf-8"))
            self.assertTrue((folder / "preview-390.png").is_file())
            self.assertTrue((folder / "preview-1366.png").is_file())
            self.assertFalse((folder / "state.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
