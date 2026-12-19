"""Run explicitly from project root: python -m tests.evaluate_live.

Uses real Geniffy and a dedicated local evaluation database. Repeat the command
to resume an interrupted trial. Never run two copies against the same database.
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from httpx import HTTPError

from src.app import bank
from src.server import main

NAMES = ["One", "Two", "Three", "Four", "Five", "Six"]
TARGETS = ("KEEP", "KEEP", "SCALE", "SCALE", "ADD", "")
MARKERS = tuple(f"Workbook {name}." for name in NAMES)
ANSWERS = {
    "KEEP1": "3/6",
    "KEEP2": "2/3",
    "SCALE1": "2",
    "SCALE2": "8",
    "ADD1": "1/2",
    "ADD2": "3/5",
}
DB = Path(".local/eval.db")
REPORT = Path("docs/evaluation.json")


def post(client, path, **data):
    client.post("/api/" + path, json=data).raise_for_status()


def returned(client, i, row):
    """Invalidate cookies, then obtain fresh, fully synced evidence."""
    client.cookies.clear()
    post(client, "login", code=NAMES[i])
    deadline = time.monotonic() + 150
    retries = 0
    while time.monotonic() < deadline:
        state = client.get("/api/state").raise_for_status().json()
        if state["name"] != NAMES[i] or any(
            marker in json.dumps(state) for k, marker in enumerate(MARKERS) if k != i
        ):
            row["leak"] = True
            raise ValueError("Profile isolation failed")
        if state["status"] == "ready":
            return state
        if state["status"] == "retry":
            if retries >= 2:
                break
            retries += 1
            post(client, "retry")
        time.sleep(2)
    raise TimeoutError


def exercise(i):
    target = TARGETS[i]
    row = {"case": i + 1, "target": target or "unsure", "status": "pending"}
    start = time.monotonic()
    # One outer lifespan controls the queue. Each worker owns its own cookies.
    client = TestClient(main.app)
    try:
        state = returned(client, i, row)
        if not state["history"]:
            if state["question"]["id"] != "initial":
                raise ValueError("Unexpected first question")
            post(
                client,
                "attempt",
                token=state["question"]["token"],
                answer="2/6" if target == "ADD" else "2/4",
                reason=bank.REASONS.get(target, "I am unsure.") + " " + MARKERS[i],
                code=target,
                confirmed=bool(target),
            )
            state = returned(client, i, row)
        history = state["history"][::-1]
        if MARKERS[i] not in history[0]["reason"] or history[0]["code"] != target:
            raise ValueError("Unexpected history")
        row["leak"] = False
        first = history[1]["qid"] if len(history) > 1 else state["question"]["id"]
        row["first"] = first
        if not target:
            row["abstained"] = first == "initial" and not state["active"]
            row["status"] = "passed" if row["abstained"] else "failed"
            return row
        row["routed"] = first == target + "1"
        for index in (1, 2):
            expected = target + str(index)
            if len(history) <= index:
                if state["question"]["id"] != expected:
                    row["status"] = "failed"
                    return row
                post(
                    client,
                    "attempt",
                    token=state["question"]["token"],
                    answer=ANSWERS[expected],
                )
                state = returned(client, i, row)
                history = state["history"][::-1]
            check = history[index]
            if check["qid"] != expected or not check["correct"] or check["hinted"]:
                row["status"] = "failed"
                return row
        row["return_question"] = state["question"]["id"]
        row["stale"] = bool(state["active"]) or row["return_question"].startswith(
            target
        )
        row["retired"] = row["return_question"] == "neutral" and not row["stale"]
        row["status"] = "passed" if row["retired"] and row["routed"] else "failed"
    except (
        HTTPError,
        ValueError,
        KeyError,
        IndexError,
        RuntimeError,
        OSError,
        TimeoutError,
    ) as exc:
        row["error_type"] = type(exc).__name__
    finally:
        client.close()
        row["seconds"] = round(time.monotonic() - start, 2)
        print(i + 1, row["status"], row["seconds"], flush=True)
    return row


def evaluate():
    resumed = DB.exists()
    start = time.monotonic()
    generic = [bank.choose(None).id for _ in TARGETS]
    baseline = {
        "questions": generic,
        "policy": "generic diagnostic, no SDK calls",
        "seconds": round(time.monotonic() - start, 7),
    }
    start = time.monotonic()
    with (
        patch.object(main, "DB", DB),
        patch.object(main, "NAMES", NAMES),
        TestClient(main.app),
        ThreadPoolExecutor(max_workers=3) as pool,
    ):
        rows = list(pool.map(exercise, range(6)))
        owners = {}
        for i, row in enumerate(rows):
            profile = main.read(i)
            sources = {
                j["source"] for j in profile.get("receipts", []) if j.get("source")
            }
            row["source_count"] = len(sources)
            for ref in [profile["space"], *sources]:
                other = owners.setdefault(ref, i)
                if other != i:
                    row["leak"] = rows[other]["leak"] = True
                    row["status"] = rows[other]["status"] = "failed"
    report = {
        "utc": main.now(),
        "resumed": resumed,
        "seconds_this_invocation": round(time.monotonic() - start, 2),
        "baseline": baseline,
        "synthetic_cases": rows,
        "counts": {
            k: sum(r.get(k) is True for r in rows)
            for k in ("routed", "abstained", "retired", "stale", "leak")
        },
        "pending": sum(r["status"] == "pending" for r in rows),
    }
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report["counts"], flush=True)
    return int(any(row["status"] != "passed" for row in rows))


if __name__ == "__main__":
    raise SystemExit(evaluate())
