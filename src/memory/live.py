"""Live Geniffy boundaries. The server alone chooses learner spaces and event IDs."""

import hashlib
import json
import os
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from geniffy import Geniffy, Memory, NotFoundError

from src.memory.probe import PDF, STATE

_TOPIC = "What fraction practice am I currently assigned for denominators or equivalent fractions?"
_LESSON = "How do we use common denominators to add fractions?"
_LOCK = threading.Lock()
_BATCH = Path(".local/syllabus.json")
_TASKS = {
    "KEEP": "adding fractions with unlike denominators",
    "SCALE": "scaling both parts of equivalent fractions",
    "ADD": "keeping the common denominator when adding fractions",
}


@lru_cache(maxsize=1)
def _client() -> Geniffy:
    load_dotenv(".env")
    return Geniffy(timeout=30, max_retries=0)


def recommendation(code: str) -> str:
    return f"My current fraction practice assignment is {_TASKS[code]}."


def write(space: str, event: str, text: str) -> str:
    """Resolve a previous ambiguous write before replaying an immutable event."""
    learner = _client().space(space)
    if not event.strip():
        raise ValueError("Missing event ID")
    try:
        return learner.sources.get(external_id=event).id
    except NotFoundError:
        return learner.memories.add(text, external_id=event).id


def wait(space: str, source: str) -> None:
    status = _client().space(space).sources.wait(source, timeout=90).status
    if status != "learned":
        raise RuntimeError("Memory processing incomplete")


def _matches(client: Geniffy, topic: str, source: str) -> list[Memory]:
    return [
        m
        for m in client.search(topic, limit=30)
        if m.source and m.source.id == source and m.status == "current"
    ]


def verify(space: str, source: str) -> int:
    learner = _client().space(space)
    briefing = learner.briefing(cue=_TOPIC)
    matches = _matches(learner, _TOPIC, source)
    targets = [
        m.id
        for m in matches
        if any(word in m.text.lower() for word in ("practi", "assign", "exercis"))
        and not any(
            word in m.text.lower() for word in ("retir", "withdraw", "no longer")
        )
    ]
    if not briefing.strip() or len(targets) != 1:
        raise RuntimeError("No unique current recommendation")
    return targets[0]


def _persist(state: dict[str, str]) -> None:
    _BATCH.parent.mkdir(exist_ok=True)
    temp = _BATCH.with_suffix(".tmp")
    temp.write_text(json.dumps(state))
    temp.replace(_BATCH)


@lru_cache(maxsize=1)
def _lesson_source() -> tuple[str, str]:
    if os.getenv("VERCEL") == "1":
        data = json.loads(os.environ["BHOOLMAP_LESSON"])
        if data["checksum"] != hashlib.sha256(PDF.read_bytes()).hexdigest():
            raise RuntimeError("Syllabus changed")
        return data["batch"], data["syllabus"]
    with _LOCK:
        digest = hashlib.sha256(PDF.read_bytes()).hexdigest()
        path = _BATCH if _BATCH.exists() else STATE
        state = json.loads(path.read_text()) if path.exists() else {}
        batch = (
            state.get("batch")
            or (state.get("run") or "bm_" + uuid.uuid4().hex[:16]) + "_batch"
        )
        if state.get("checksum") != digest or not state.get("syllabus"):
            _persist({"batch": batch})
            source = (
                _client()
                .space(batch)
                .memories.add_file(str(PDF), external_id="equal_units")
                .id
            )
        else:
            source = state["syllabus"]
        _persist({"batch": batch, "checksum": digest, "syllabus": source})
        wait(batch, source)
        return batch, source


def syllabus() -> str:
    batch, source = _lesson_source()
    for note in _matches(_client().space(batch), _LESSON, source):
        if "common denominator" in note.text.lower():
            return note.text
    raise RuntimeError("Syllabus evidence unavailable")


def recall(space: str, active: dict[str, str | int] | None) -> str:
    if active is None:
        _client().space(space).briefing(cue=_TOPIC)
    elif verify(space, str(active["source"])) != active["mid"]:
        raise RuntimeError("Recommendation changed")
    return syllabus()


def correct(space: str, active: dict[str, str | int], disputed: bool) -> None:
    """Retire only an issued recommendation. Reconcile an interrupted PATCH by ID."""
    learner = _client().space(space)
    mid = int(active["mid"])
    source = str(active["source"])
    task = _TASKS[str(active["code"])]
    reason = "after disputing the diagnosis" if disputed else "after two unaided checks"
    replacement = f"I retired my practice assignment on {task} {reason}."
    old = learner.memories.get(mid).memory
    if not old.source or old.source.id != source or old.id != mid:
        raise RuntimeError("Correction source mismatch")
    if old.status == "current":
        if verify(space, source) != mid:
            raise RuntimeError("Correction target changed")
        learner.memories.correct(mid, replacement)
    elif old.status != "struck":
        raise RuntimeError("Ambiguous correction target")

    # An interrupted response can leave the old fact struck before the new one
    # is searchable. Never replay the PATCH against a struck memory.
    for attempt in range(8):
        if attempt:
            time.sleep(2)
        if learner.memories.get(mid).memory.status != "struck":
            continue
        briefing = learner.briefing(cue=_TOPIC)
        facts = learner.search(replacement, limit=30)
        if old.text in briefing or any(m.id == mid for m in facts):
            continue
        evidence = {}
        for m in facts:
            if m.status != "current" or not m.source or m.source.title != "Correction":
                continue
            # Match the original correction statement, independent of how
            # Geniffy split or paraphrased the replacement.
            quote = learner.memories.get(m.id).memory.quote or ""
            if not m.source.id:
                continue
            parts = evidence.setdefault(m.source.id, set())
            parts.add(quote.strip().rstrip("."))
            if (
                replacement.rstrip(".") in parts
                or {f"I retired my practice assignment on {task}", reason} <= parts
            ):
                return
    raise RuntimeError("Correction recall pending")
