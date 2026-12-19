from xml.etree.ElementTree import fromstring

import pytest

from src.app.bank import QUESTIONS, REASONS, choose, grade


@pytest.mark.parametrize(
    "qid,answer",
    [
        ("initial", "3/4"),
        ("KEEP1", "3/6"),
        ("KEEP1", "1/2"),
        ("KEEP2", "2/3"),
        ("KEEP3", " 10 / 16 "),
        ("SCALE1", "2"),
        ("SCALE2", "8"),
        ("SCALE3", "6"),
        ("ADD1", "2/4"),
        ("ADD1", "1/2"),
        ("ADD2", "3/5"),
        ("ADD3", "5/8"),
        ("neutral", "3/4"),
    ],
)
def test_grading(qid: str, answer: str) -> None:
    assert grade(qid, answer)
    assert not grade(qid, "0")


@pytest.mark.parametrize(
    "answer", ["", "x", "1/0", "0 / 00", "1/2/3", "1/2 + 1/4", "9" * 100]
)
def test_invalid_input(answer: str) -> None:
    with pytest.raises(ValueError):
        grade("initial", answer)


def test_same_answer_different_reasons() -> None:
    assert not grade("initial", "2/4")
    assert not grade("initial", "2/6")
    assert choose("KEEP").expression == "1/3 + 1/6"
    assert choose("SCALE").expression == "1/2 = ?/4"
    assert choose("ADD").expression == "1/4 + 1/4"
    assert choose(None).id == "initial"
    assert choose("neutral").id == "neutral"
    with pytest.raises(ValueError):
        choose("untrusted")
    for code in REASONS:
        assert len({choose(code, i).id for i in range(3)}) == 3
        assert choose(code, 3) == choose(code)


def test_accessible_diagrams() -> None:
    for question in QUESTIONS.values():
        svg = fromstring(question.svg)
        assert svg.attrib["role"] == "img"
        assert svg.attrib["aria-label"]
        assert svg.attrib["viewBox"]
