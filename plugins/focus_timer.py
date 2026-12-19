"""Control the same local countdown as the desktop command box."""
from core.focus import timer

PLUGIN = {
    "name": "focus_timer",
    "description": "Start or manage a Pomodoro focus session on the HUD. Defaults to 25 minutes of focus and a 5 minute break. Set break_minutes to 0 for focus only.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["start", "pause", "resume", "status", "cancel"]},
            "minutes": {"type": "INTEGER", "description": "1 to 180 whole focus minutes"},
            "break_minutes": {"type": "INTEGER", "description": "0 to 60 whole break minutes"},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "status")).strip().lower()
        return timer.command(action, parameters.get("minutes", 25), parameters.get("break_minutes", 5))
    except Exception:
        return "I couldn't read the focus timer request."
