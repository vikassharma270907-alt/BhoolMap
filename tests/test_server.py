"""Offline acceptance checks. No network, persistent profiles, or API key required."""

import time
from collections.abc import Iterator
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from src.app.bank import REASONS
from src.memory import live

with patch("dotenv.load_dotenv"):
    from src.server import main

NOTE = "Use a common denominator."


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(main, "DB", tmp_path / "test.db")
    monkeypatch.setattr(live, "_client", lambda: pytest.fail("Unexpected SDK use"))
    monkeypatch.setattr(live, "recall", lambda space, active: NOTE)
    monkeypatch.setattr(live, "write", lambda space, event, text: f"source-{event}")
    monkeypatch.setattr(live, "wait", lambda space, source: None)
    monkeypatch.setattr(live, "verify", lambda space, source: 100)
    monkeypatch.setattr(live, "syllabus", lambda: NOTE)
    monkeypatch.setattr(main, "TEACHER", "chalk")
    monkeypatch.setattr(live, "correct", Mock(return_value=None), raising=False)
    with TestClient(main.app) as browser:
        yield browser


def login(client: TestClient, code: str) -> None:
    assert client.post("/api/login", json={"code": code}).is_success


def state(client: TestClient) -> dict:
    result = client.get("/api/state")
    assert result.is_success
    return result.json()


def settled(client: TestClient) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        data = state(client)
        if data["status"] != "pending":
            return data
        time.sleep(0.05)
    pytest.fail("Sync did not settle")


def initial(client: TestClient, code: str = "KEEP") -> dict:
    question = settled(client)["question"]
    assert question["id"] == "initial"
    assert "answer" not in question
    return {
        "token": question["token"],
        "answer": "2/4",
        "code": code,
        "reason": REASONS[code],
        "confirmed": True,
    }


def test_isolation_and_replay(client: TestClient) -> None:
    assert state(client)["name"] is None
    login(client, "asha")
    item = initial(client)
    assert client.post("/api/attempt", json=item).is_success
    assert not client.post("/api/attempt", json=item).is_success
    first = settled(client)
    assert len(first["history"]) == 1
    assert first["question"]["id"] == "KEEP1"
    token = first["question"]["token"]
    login(client, "rafi")
    assert not client.post("/api/hint", json={"token": token}).is_success
    assert not client.post("/api/attempt", json={**item, "token": token}).is_success
    assert not state(client)["history"]
    assert client.post("/api/attempt", json=initial(client, "SCALE")).is_success
    assert settled(client)["question"]["id"] == "SCALE1"
    login(client, "asha")
    assert settled(client)["question"]["id"] == "KEEP1"


@pytest.mark.parametrize(
    "changes",
    [{"answer": "1/0"}, {"code": "FAKE"}, {"code": "SCALE"}, {"confirmed": False}],
)
def test_invalid_submission(client: TestClient, changes: dict) -> None:
    login(client, "mita")
    item = initial(client)
    result = client.post("/api/attempt", json={**item, **changes})
    assert 400 <= result.status_code < 500
    assert not state(client)["history"]


def test_pending_then_hint(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    gate = Event()
    monkeypatch.setattr(live, "wait", lambda space, source: gate.wait(5))
    login(client, "asha")
    try:
        assert client.post("/api/attempt", json=initial(client)).is_success
        pending = state(client)
        assert pending["status"] == "pending"
        assert not pending.get("question")
    finally:
        gate.set()
    token = settled(client)["question"]["token"]
    result = client.post("/api/hint", json={"token": token}).json()
    assert result["note"] == NOTE
    assert result["hint"]


def test_offline_recall_blocks_personalization(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    login(client, "asha")
    assert client.post("/api/attempt", json=initial(client)).is_success
    assert settled(client)["question"]["id"] == "KEEP1"

    def offline(space: str, active: dict) -> str:
        raise TimeoutError("private failure details")

    with monkeypatch.context() as patch:
        patch.setattr(live, "recall", offline)
        failed = state(client)
        assert failed["status"] == "retry"
        assert not failed.get("question")
        assert "private failure details" not in str(failed)
    client.post("/api/retry", json={})
    assert settled(client)["question"]["id"] == "KEEP1"


def test_index_timeout_reuses_receipt(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    written = []

    def record(space: str, event: str, text: str) -> str:
        written.append(event)
        return f"source-{event}"

    def offline(space: str, source: str) -> None:
        raise TimeoutError

    monkeypatch.setattr(live, "write", record)
    login(client, "mita")
    with monkeypatch.context() as patcher:
        patcher.setattr(live, "wait", offline)
        assert client.post("/api/attempt", json=initial(client)).is_success
        data = settled(client)
        assert data["status"] == "retry" and not data.get("question")
        assert len(written) == 1
    assert client.post("/api/retry", json={}).is_success
    data = settled(client)
    assert data["question"]["id"] == "KEEP1"
    assert len(written) == len(set(written)) == 2
    assert len(data["history"]) == 1


def test_unclassified_and_logout(client: TestClient) -> None:
    login(client, "asha")
    item = {**initial(client), "code": "", "reason": "Unsure", "confirmed": False}
    assert client.post("/api/attempt", json=item).is_success
    data = settled(client)
    assert not data["active"] and data["history"][0]["reason"] == "Unsure"
    assert client.post("/api/logout", json={}).is_success
    assert state(client)["name"] is None
    assert client.post("/api/attempt", json=item).status_code == 403


def start(client: TestClient, learner: str, code: str) -> dict:
    login(client, learner)
    payload = initial(client, code)
    if code == "ADD":
        payload["answer"] = "2/6"
    assert client.post("/api/attempt", json=payload).is_success
    data = settled(client)
    assert data["question"]["id"] == code + "1"
    return data


def answer_check(client: TestClient, data: dict, answer: str) -> dict:
    body = {"token": data["question"]["token"], "answer": answer}
    assert client.post("/api/attempt", json=body).is_success
    return settled(client)


@pytest.mark.parametrize("hint", [True, False])
def test_streak_reset_and_retirement(client: TestClient, *, hint: bool) -> None:
    first = start(client, "mita", "ADD")
    second = answer_check(client, first, "1/2")
    assert second["streak"] == 1
    if hint:
        assert client.post(
            "/api/hint", json={"token": second["question"]["token"]}
        ).is_success
    third = answer_check(client, second, "3/5" if hint else "3/10")
    assert third["streak"] == 0
    fourth = answer_check(client, third, "5/8")
    assert fourth["streak"] == 1 and fourth["question"]["id"] != third["question"]["id"]
    live.correct.assert_not_called()
    final = answer_check(client, fourth, "2/4")
    assert not final["active"] and final["question"]["id"] == "neutral"
    live.correct.assert_called_once()
    login(client, "mita")
    reopened = settled(client)
    assert reopened["question"]["id"] == "neutral"
    assert reopened["history"][-1]["reason"] == REASONS["ADD"]


def test_dispute(client: TestClient) -> None:
    original = start(client, "asha", "KEEP")
    change = {
        "token": original["question"]["token"],
        "code": "SCALE",
        "reason": REASONS["SCALE"],
        "confirmed": True,
    }
    assert client.post("/api/dispute", json=change).is_success
    updated = settled(client)
    assert updated["question"]["id"] == "SCALE1"
    assert updated["active"]["reason"] == REASONS["SCALE"]
    assert updated["history"][-1]["reason"] == REASONS["KEEP"]
    assert not client.post("/api/dispute", json=change).is_success
    live.correct.assert_called_once()


def test_teacher_counts_and_privacy(client: TestClient) -> None:
    start(client, "asha", "ADD")
    start(client, "mita", "ADD")
    start(client, "rafi", "SCALE")
    login(client, "chalk")
    report = state(client)
    assert report["teacher"] and report["total"] == 3 and report["pending"] == 0
    assert report["rows"][0]["code"] == "ADD"
    assert all(row["activity"] for row in report["rows"])
    assert {row["code"]: row["count"] for row in report["rows"] if row["count"]} == {
        "ADD": 2,
        "SCALE": 1,
    }
    for private in ["history", "Asha", "Rafi", "Mita", *REASONS.values()]:
        assert private not in str(report)
    login(client, "mita")
    second = answer_check(client, settled(client), "1/2")
    answer_check(client, second, "3/5")
    login(client, "chalk")
    assert {
        row["code"]: row["count"] for row in state(client)["rows"] if row["count"]
    } == {"ADD": 1, "SCALE": 1}
