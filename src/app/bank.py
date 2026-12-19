"""Authored fraction checks. Only pass public question fields to the browser."""

import re
from dataclasses import dataclass
from fractions import Fraction

REASONS = {
    "KEEP": "I added the top numbers and kept the bigger bottom number.",
    "SCALE": "I changed 1/2 into 1/4 so the bottoms match.",
    "ADD": "I added both tops and both bottoms.",
}


@dataclass(frozen=True)
class Question:
    id: str
    code: str | None
    prompt: str
    expression: str
    svg: str
    hint: str
    answer: Fraction


def _svg(label: str, marks: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 336 102" '
        f'role="img" aria-label="{label}" style="width:100%;max-width:32rem">'
        f"{marks}</svg>"
    )


def _strips(a: int, b: int, c: int | None, d: int) -> str:
    marks = ""
    for count, pieces, y, fill in [(a, b, 9, "#14796e"), (c, d, 57, "#b74721")]:
        for i in range(pieces):
            color = fill if count and i < count else "#e4e8ed"
            marks += (
                f'<rect x="{18 + 300 * i / pieces}" y="{y}" width="{300 / pieces - 2}" '
                f'height="34" rx="3" fill="{color}"/>'
            )
    bottom = f"{c} of {d} shaded" if c else f"{d} empty pieces"
    return _svg(f"Equal strips, {a} of {b} shaded above, {bottom} below.", marks)


def _line(start: int, pieces: int) -> str:
    marks = '<path d="M18 46H318" stroke="#243349" stroke-width="3"/>'
    for i in range(pieces + 1):
        x = 18 + i * 300 / pieces
        marks += f'<path d="M{x} 37v18" stroke="#243349" stroke-width="2"/>'
        if i in (0, pieces, start):
            label = f"{i}/{pieces}" if i == start else str(i // pieces)
            marks += (
                f'<text x="{x}" y="80" text-anchor="middle" font-size="17" '
                f'fill="#243349">{label}</text>'
            )
        if i == start:
            marks += f'<circle cx="{x}" cy="46" r="8" fill="#b74721"/>'
    return _svg(f"Zero to one in {pieces} steps. Start at {start}/{pieces}.", marks)


def _sum(qid: str, a: int, b: int, c: int, d: int) -> Question:
    code = qid[:-1] if qid[:-1] in REASONS else None
    expr = f"{a}/{b} + {c}/{d}"
    if code == "ADD":
        prompt = f"Plot {expr} on the number line. Enter the landing point."
        hint = f"Why must adding a positive {c}/{d} move you to the right?"
        svg = _line(a, b)
    else:
        prompt = "Find the sum."
        if qid == "KEEP1":
            prompt = f"For {expr}, is it enough to keep 6 and add 1 + 1? Show the sum."
        hint = "Split both strips into equal-sized pieces before counting."
        svg = _strips(a, b, c, d)
    return Question(qid, code, prompt, expr, svg, hint, Fraction(a, b) + Fraction(c, d))


def _scale(qid: str, a: int, b: int, d: int) -> Question:
    expr = f"{a}/{b} = ?/{d}"
    return Question(
        qid,
        "SCALE",
        f"Complete {expr}. Enter the missing number.",
        expr,
        _strips(a, b, None, d),
        f"Each old piece splits into {d // b}. Multiply the shaded count by {d // b} too.",
        Fraction(a * d, b),
    )


QUESTIONS = {
    q.id: q
    for q in (
        _sum("initial", 1, 2, 1, 4),
        _sum("KEEP1", 1, 3, 1, 6),
        _sum("KEEP2", 1, 2, 1, 6),
        _sum("KEEP3", 1, 4, 3, 8),
        _scale("SCALE1", 1, 2, 4),
        _scale("SCALE2", 2, 3, 12),
        _scale("SCALE3", 3, 4, 8),
        _sum("ADD1", 1, 4, 1, 4),
        _sum("ADD2", 2, 5, 1, 5),
        _sum("ADD3", 3, 8, 2, 8),
        Question(
            "neutral",
            None,
            "Which fraction is larger?",
            "3/4 or 2/3",
            _strips(3, 4, 2, 3),
            "Compare the two shaded lengths.",
            Fraction(3, 4),
        ),
    )
}


def choose(code: str | None, index: int = 0) -> Question:
    """The caller verifies the active recommendation before calling this."""
    if code is None:
        return QUESTIONS["initial"]
    if code == "neutral":
        return QUESTIONS["neutral"]
    if code not in REASONS or index < 0:
        raise ValueError("Unknown exercise path.")
    return QUESTIONS[f"{code}{index % 3 + 1}"]


def grade(qid: str, answer: str) -> bool:
    """Invalid syntax must not count as a wrong attempt."""
    if len(answer) > 48:
        raise ValueError("Please shorten your answer.")
    match = re.fullmatch(r"([+-]?[0-9]{1,18})(?:\s*/\s*([0-9]{1,18}))?", answer.strip())
    if not match:
        raise ValueError("Enter a whole number or a fraction such as 1/3.")
    denominator = int(match[2] or 1)
    if denominator == 0:
        raise ValueError("The bottom number cannot be zero.")
    return Fraction(int(match[1]), denominator) == QUESTIONS[qid].answer
