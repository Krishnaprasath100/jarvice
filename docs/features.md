# JARVIS Mark LVIII feature guide

This guide describes the desktop project and its Gemini Live setup on 18 December 2026. The tool registry returned **31 enabled tools** across eight built-in commands, twenty actions and three plugins. The desktop controls and the phone dashboard add features outside that count. Availability depends on your provider, permissions, local apps and account connections.

## Animated face

The default **Plush** companion has a cream fleece body, pink cheeks and glossy eyes. The desktop renders the model in 3D as it turns, blinks, listens and speaks. Choose **Look → Face model** to change companions. Under **Motion**, choose **Calm** to reduce movement or **Still** to stop body movement. Expressions and speech remain active.

![Plush companion looking up, speaking and resting](plush-poses.png)

The Classic layout pairs a cream background with terracotta controls. Headings use Century Gothic and body text uses Calibri when available. The **Overview** button toggles the system panels. Switch between **Conversation** and **Activity** to read messages or review system updates. A dot marks new entries on the other tab.

[Compact desktop with example data](companion-small.png) · [Appearance panel](companion-options.png)

On the phone, enter the eight-character key from **Setup → Remote control**. The [pairing screen](plush-phone-login.png) and [chat dashboard](plush-phone-app.png) use a short animation rendered from the same model. Devices that request reduced motion receive a still image. To regenerate both assets, run `python -m tools.render_companion` from the project root.

**Ctrl+F** opens message search. Type a word and press Enter to view the results. The message box keeps your draft. The **Build**, **Focus** and **Practice** buttons insert commands for review before sending.

### Optional Spider-Man face

[Watch the animated preview](spider-hud.gif) · [See the appearance settings](spider-mask.png)

![The 3D mask in the listening state](spider-hud.png)

The Spider-Man face uses the project's bundled model, a sculpted mesh, woven fabric, raised webs, curved shutters and moving highlights. It turns toward the pointer and JARVIS can glance at the panels. Speech timing moves the jaw. The lenses narrow when JARVIS sleeps, react to the conversation and blink while awake. The preview uses simulated audio levels and reactions.

- Select **LOOK → FACE MODEL → SPIDER-MAN**. You can also pick **ANDROID**, **HOLO** or **LEGACY**. The **CENTRE** row switches between the face, Arc Core and Reactor.
- Turn off **PARALLAX** to disable cursor tracking. No camera is needed for movement.
- Select **CALM** to reduce head movement or **STILL** to stop head turns and automatic blinking. Speech articulation and status cues remain active.
- Change the HUD accent, background, glow, panel opacity, visible side panels, scan lines and startup animation. The accent changes the reflected light on the mask.

## What you can ask for

| Area | Features | Try saying |
|---|---|---|
| Conversation | Gemini Live voice and typed chat, wake word, interruption, microphone and output selection, optional push-to-talk, language and voice controls | “Hey Jarvis, explain this in Tamil.” |
| Personal memory | Save and recall facts, session context and conversation search | “Remember that I prefer short answers.” |
| Screen and camera | Capture and explain the current screen or a webcam image, then close the camera view | “Explain the error on my screen.” |
| Browser and search | Search the web, read pages, follow links and interact with browser controls | “Open my browser and search for beginner robotics tutorials.” |
| Research | Background reports, source checks, progress, steering, early finish and cancellation | “Research home solar power in the background and write a short report.” |
| Websites and apps | Generate a brief, choose a stack, open Antigravity when installed, write source, run a browser journey at two widths, attempt repairs and display a local preview | “Create a habit tracker with weekly streaks.” |
| Programming | Explain, write and run code, improve an attached project, show coding progress | “Review the code in this project folder.” |
| Files | List, create, read, copy, move, rename and delete files, summarize documents and answer questions | “Summarize this PDF in five points.” |
| Desktop | Open apps, focus or snap windows, click, type, scroll, use shortcuts, change wallpaper and organize desktop files | “Snap Calculator to the right.” |
| System | CPU, RAM, network, GPU and temperature readings where supported, volume, display brightness, Wi-Fi and power controls | “What is using my system resources?” |
| Scheduling | Timed reminders, startup and idle routines, recurring schedules, quiet hours, briefings and topic monitors | “Remind me to stretch in 20 minutes.” |
| Study | Timed focus and break sessions, interactive multiple-choice quizzes, scoring and another attempt at missed questions | “Quiz me on the water cycle.” |
| Messaging | WhatsApp chat and contact management, drafting and sending, plus messaging through supported desktop apps | “Draft a WhatsApp message thanking my team.” |
| Media | Show a picture or video in the HUD, play and summarize YouTube content, control playback | “Play a beginner piano tutorial.” |
| Travel and weather | Search Google Flights and ask for current weather or a forecast | “What is the forecast for Chennai tomorrow?” |
| Games | Steam and Epic Games launcher actions for downloads, installs and updates, depending on installed clients | “Check for Steam game updates.” |
| Phone | Pair through Remote Control, send commands, wake the assistant, use phone audio and transfer files | Open **Remote Control** on the desktop to pair. |
| Control and recovery | Tool permissions, confirmation prompts, an input-lock screen with PIN support, undo for supported recent changes, shut down JARVIS | “Undo the last file move.” |

## Typed shortcuts

| Command | Result |
|---|---|
| `/help` | Show the command reference |
| `/build website for my bakery` | Start an independent website project |
| `/build a reading tracker` | Start an interactive browser app |
| `/build status` | Inspect the current or last job |
| `/focus 25 5` | Start 25 minutes of work and a five-minute break |
| `/focus pause`, `/focus resume`, `/focus status`, `/focus cancel` | Manage the timer |
| `/practice` | Start five offline arithmetic questions |
| `/retry` | Practise questions missed in the last quiz |
| `/find budget` | Find matching messages in this session |

## What needs setup

- **Enabled plugins** are Focus Timer, Study Quiz and WhatsApp Control. WhatsApp still needs a connected account.
- **Installed but disabled plugins** are Gmail Control, Antigravity Control, application downloader, prompt writer, OmniVoice TTS and six NVIDIA plugins covering skills, BioNeMo, DOCA, Maxine, NVFlare and TAO. Some require additional software or accounts.
- **AI engines** include Gemini Live and an alternative pipeline with configurable speech recognition, language model and voice providers. Check the Providers panel for credentials and downloadable model requirements. Vision and tool support vary by engine.
- **Website builder** uses the configured coding provider through JARVIS. It can open the project folder and prompt in Antigravity independently of the optional IDE control plugin. It creates local browser projects with JavaScript or TypeScript and a Python/SQLite service. It does not publish a site or package native mobile apps. Browser checks cover one generated journey.
- **Phone access** depends on local network connectivity and pairing. The dashboard can use HTTPS. Check the selected transport before transferring sensitive files.
- **Face recognition** is mentioned in older release notes. The separate Face Lock plugin is absent from this checkout. The animated mask is purely visual.

## Where the features live

| Project area | Responsibility |
|---|---|
| `main.py`, `ui.py`, `gui/` | Voice session, built-in tools, Qt signals, HUD, controls, content panels and settings |
| `core/plush_avatar.py`, `core/studio_avatar.py`, `core/spiderman_avatar.py`, `core/android_avatar.py`, `core/avatar_reactions.py` | Face geometry, materials, shared rendering and reaction cues |
| `actions/`, `plugins/`, `core/action_loader.py`, `core/plugin_loader.py` | Tool discovery, settings and execution |
| `core/tasks/`, `agents/`, `core/routines/` | Background research, saved jobs and scheduled work |
| `core/product_builder.py`, `core/project_checks.py`, `core/project_preview.py` | Code generation, browser testing and project previews |
| `memory/`, `providers/`, `dashboard/` | Preferences and memory, engine adapters and phone interface |

The inventory comes from the local registrations, configuration and code. External services, hardware controls and account-dependent actions were not exercised as part of this review.
