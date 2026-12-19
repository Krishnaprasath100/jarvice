# Desktop architecture and verification

## What changed

| Project area | Existing responsibility | Integration |
|---|---|---|
| `main.py`, `providers/`, `core/viseme.py` | Run the selected conversation engine and schedule audio and mouth shapes. | The android accepts the same audio and transcript timing as the hologram. No extra microphone, camera, or transcription session is started. |
| `core/avatar_mesh.py`, `core/avatar.py` | Build the head, apply the jaw and expression rig, and rotate the mesh. | `core/android_avatar.py` shares this rig, adds a fitted jaw, and renders an opaque shell with interpolated normals, studio lighting, optical irises and inset plates. It keeps the shared mesh unchanged. |
| `ui.py`, `gui/` | Own the single Qt application, window, HUD and quiz board. | The HUD selects the face at runtime. The existing Qt clock polls the focus timer. The quiz board now scrolls and keeps the questions needed for a retry. |
| `memory/config_manager.py` | Validate and save preferences. | `hud_style` selects the centre and `ui_look.face_model` selects the face. Legacy mode reads the previous avatar selection. |
| `actions/`, `plugins/`, `core/plugin_loader.py` | Dispatch tools on workers. | The loader discovers `focus_timer` and `study_quiz`. The quiz plugin validates the supplied choices and uses the existing thread-safe `show_quiz` method. |
| `core/tasks/`, `agents/`, `core/routines/` | Run long jobs and recurring work. | The focus clock only measures elapsed time. It needs no background agent or scheduled job. |
| `dashboard/` | Provide remote control and session updates. | The timer can be queried through the voice tool. The 3D view, local command box and interactive quiz board are desktop features. |

## Limits and recovery

- The rendering path is CPU-based. It caps the shaded surface resolution, reuses unchanged frames and keeps the collar cached. The model is a stylized android, with software lighting and projected mechanical details. If rendering fails, the HUD logs the failure and tries the hologram, then the core.
- The timer uses a monotonic clock. Focus accepts 1–180 minutes and the optional break accepts 0–60 minutes. The HUD shows progress, logs phase changes and requests a window alert. A second start leaves the existing session running.
- Session search indexes only user and assistant entries received by the desktop log, up to 8,000 characters per entry. Search, retry and timer state live in memory. Existing assistant memory and provider history settings are independent.
- The quiz tool checks formatting, option uniqueness and exact answer membership. A provider can still supply an incorrect answer. Smaller local models may omit a tool under their configured tool budget.

## Local verification

Run `.venv\Scripts\python.exe -m unittest tools.test_android_hud -v` from the project root on Windows. The tests use Qt offscreen and a simulated clock. They cover rendering, motion, speech, theme changes, fallback, local commands, quiz scoring and plugin handoff from a worker.

The [preview](android-hud.png) is an offscreen capture of the desktop window with example conversation text. To check live audio, ask JARVIS for a quiz and watch the jaw during the spoken response. Answer one question incorrectly, finish the quiz, and enter `/retry` to check that only missed questions return.
