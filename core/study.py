"""Local practice questions and grading for the on-screen quiz board."""
from __future__ import annotations

import random


def grade_choice(question, given):
    return question["answer"] == given


def arithmetic(count=5):
    questions = []
    for code in random.sample(range(12 * 12 * 3), count):
        pair, op = divmod(code, 3)
        a, b = divmod(pair, 12)
        a, b = a + 1, b + 1
        if op == 1 and b > a:
            a, b = b, a
        symbol = ("+", "−", "×")[op]
        value = (a+b, a-b, a*b)[op]
        offsets = random.sample([n for n in range(-5, 6) if n and value+n >= 0], 3)
        choices = [str(value)] + [str(value+n) for n in offsets]
        random.shuffle(choices)
        questions.append({"question": f"{a} {symbol} {b} = ?", "options": choices,
                          "answer": str(value), "note": f"{a} {symbol} {b} = {value}"})
    return questions


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError
    return " ".join(value.split())


def choices(items):
    """Reject incomplete questions and ambiguous answer keys before display."""
    if not isinstance(items, list) or not 1 <= len(items) <= 10:
        raise ValueError
    questions = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError
        options = item.get("options")
        if not isinstance(options, list) or not 2 <= len(options) <= 4:
            raise ValueError
        options = [_text(option, 72) for option in options]
        if len(set(options)) != len(options):
            raise ValueError
        answer = _text(item.get("answer"), 72)
        if answer not in options:
            raise ValueError
        note = item.get("note")
        questions.append({"question": _text(item.get("question"), 240),
                          "options": options, "answer": answer,
                          "note": _text(note, 240) if note else ""})
    return questions
