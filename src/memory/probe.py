"""Live-only Geniffy checkpoint. Run from the repository root."""

import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv
from geniffy import Geniffy, GeniffyError

from src.app.bank import grade

PDF = Path("docs/equal-units.pdf")
STATE = Path(".local/probe.json")
TOPIC = "What fraction practice does this learner need for adding denominators?"
NOTE = "Current fraction practice is needed because I add both numerators and denominators when adding fractions."
REPLACEMENT = "I have retired denominator addition practice after two unaided checks. My next activity is comparing fractions."


def require(ok, message):
    if not ok:
        raise RuntimeError(message)
    print("PASS", message, flush=True)


def save(state):
    STATE.parent.mkdir(exist_ok=True)
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(state))
    temp.replace(STATE)


def learn(space, source_id):
    result = space.sources.wait(source_id, timeout=90)
    require(result.status == "learned", "source learned")


def matches(space, query, source_id):
    space.briefing(cue=query)
    return [
        m
        for m in space.search(query)
        if m.source and m.source.id == source_id and m.status == "current"
    ]


def main():
    load_dotenv(".env")
    if not os.getenv("GENIFFY_API_KEY"):
        sys.exit("BLOCKED: set GENIFFY_API_KEY locally")
    client = Geniffy()
    state = (
        json.loads(STATE.read_text())
        if STATE.exists()
        else {"run": "bm_" + uuid.uuid4().hex[:16]}
    )
    save(state)
    prefix = state["run"]
    learner = client.space(prefix + "_a")
    other = client.space(prefix + "_b")
    batch = client.space(prefix + "_batch")
    if len(sys.argv) == 1:
        if "recommendation" not in state:
            state["recommendation"] = learner.memories.add(
                NOTE, external_id="recommendation_1"
            ).id
            save(state)
        learn(learner, state["recommendation"])
        sys.exit(subprocess.call([sys.executable, "-m", "src.memory.probe", "recall"]))
    if "target" not in state:
        found = matches(learner, TOPIC, state["recommendation"])
        candidates = [
            m
            for m in found
            if "practi" in m.text.lower() and "fraction" in m.text.lower()
        ]
        require(
            len(candidates) == 1,
            "fresh process found one source-linked teaching recommendation",
        )
        require(
            not other.briefing(cue=TOPIC).strip() and not other.search(TOPIC),
            "second space empty",
        )
        state["target"] = candidates[0].id
        save(state)
    if not state.get("correcting"):
        require(
            grade("ADD1", "1/2") and grade("ADD2", "3/5"),
            "two synthetic answers graded",
        )
        mastery = learner.memories.add(
            "On 19 December 2026 the synthetic learner passed two different unaided checks on adding fractions.",
            external_id="mastery_1",
        )
        state["mastery"] = mastery.id
        save(state)
        learn(learner, mastery.id)
        state["correcting"] = True
        save(state)
        learner.memories.correct(state["target"], REPLACEMENT)
    for _ in range(12):
        learner.briefing(cue=TOPIC)
        results = learner.search(TOPIC + " comparing fractions")
        if all(m.id != state["target"] for m in results) and any(
            "compar" in m.text.lower() and m.status == "current" for m in results
        ):
            break
        time.sleep(3)
    else:
        sys.exit(
            "PENDING: verify correction before retrying. No automatic second correction."
        )
    require(True, "new recommendation recalled and obsolete memory absent from search")
    digest = hashlib.sha256(PDF.read_bytes()).hexdigest()
    if state.get("checksum") != digest:
        state["syllabus"] = batch.memories.add_file(
            str(PDF), external_id="equal_units"
        ).id
        state["checksum"] = digest
        save(state)
    learn(batch, state["syllabus"])
    notes = matches(
        batch, "How do we use common denominators to add fractions?", state["syllabus"]
    )
    require(
        any("denominator" in m.text.lower() for m in notes),
        "shared PDF passage retrieved",
    )


if __name__ == "__main__":
    try:
        main()
    except (GeniffyError, OSError, ValueError, RuntimeError) as exc:
        sys.exit(
            "BLOCKED: "
            + type(exc).__name__
            + (" " + str(exc) if type(exc) is RuntimeError else "")
        )
