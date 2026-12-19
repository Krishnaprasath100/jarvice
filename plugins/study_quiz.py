"""Give the existing quiz board questions supplied by the conversation."""
from core.study import choices, grade_choice

PLUGIN = {
    "name": "study_quiz",
    "description": "Create an interactive quiz on any requested topic. Supply 1–10 multiple-choice questions in the user's language, each with 2–4 short options, the exact correct option text and a brief explanation. Do not read answers aloud.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "topic": {"type": "STRING"},
            "questions": {"type": "ARRAY", "items": {
                "type": "OBJECT",
                "properties": {
                    "question": {"type": "STRING"},
                    "options": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "answer": {"type": "STRING", "description": "Exact text of one option"},
                    "note": {"type": "STRING", "description": "Why the answer is correct"},
                },
                "required": ["question", "options", "answer"],
            }},
        },
        "required": ["topic", "questions"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    if not callable(getattr(player, "show_quiz", None)):
        return "Interactive quizzes need the desktop HUD."
    try:
        topic = " ".join(str(parameters.get("topic") or "Quiz").split())[:48]
        questions = choices(parameters.get("questions"))
        player.show_quiz(topic, questions, grade_choice)
        return f"Sent {len(questions)} questions to the quiz board."
    except (ValueError, TypeError, AttributeError):
        return "Please supply 1–10 questions with distinct short options and an exact answer."
    except Exception:
        return "I couldn't send the quiz to the desktop."
