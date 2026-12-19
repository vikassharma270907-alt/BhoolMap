"""Regression cases for correction text split across multiple learned facts."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.memory import live


@pytest.mark.parametrize("separate", [False, True])
def test_split_quotes_require_one_correction_source(monkeypatch, *, separate):
    old = SimpleNamespace(
        id=8,
        status="struck",
        source=SimpleNamespace(id="old"),
        text="Obsolete assignment",
    )
    facts = [
        SimpleNamespace(
            id=idx,
            status="current",
            source=SimpleNamespace(
                title="Correction", id=str(idx) if separate else "new"
            ),
        )
        for idx in (9, 10)
    ]
    memories = {
        8: old,
        9: SimpleNamespace(
            quote="I retired my practice assignment on keeping the common denominator when adding fractions"
        ),
        10: SimpleNamespace(quote="after two unaided checks"),
    }
    client = Mock()
    learner = client.space.return_value
    learner.memories.get.side_effect = lambda mid: SimpleNamespace(memory=memories[mid])
    learner.briefing.return_value = "Retired"
    learner.search.return_value = facts
    monkeypatch.setattr(live, "_client", lambda: client)
    monkeypatch.setattr(live.time, "sleep", lambda duration: None)
    active = {"mid": 8, "source": "old", "code": "ADD"}
    if separate:
        with pytest.raises(RuntimeError, match="pending"):
            live.correct("synthetic", active, disputed=False)
    else:
        live.correct("synthetic", active, disputed=False)
    learner.memories.correct.assert_not_called()
