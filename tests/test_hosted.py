"""Serverless demo isolation and concurrent update checks without network access."""

import copy

import pytest
from fastapi.testclient import TestClient

from src.server import hosted, main


def test_separate_classrooms(monkeypatch):
    store = {}

    def read(i, factory):
        key = (hosted.visitor.get(), i)
        return copy.deepcopy(store.get(key) or factory(key[0]))

    def save(i, p):
        store[(hosted.visitor.get(), i)] = copy.deepcopy(p)

    monkeypatch.setattr(main, "HOSTED", True)
    monkeypatch.setattr(main, "hosted", hosted, raising=False)
    monkeypatch.setattr(hosted, "read", read)
    monkeypatch.setattr(hosted, "save", save)
    monkeypatch.setattr(main.live, "recall", lambda *_: "Common denominator")
    with TestClient(main.app) as first, TestClient(main.app) as second:
        for client in (first, second):
            assert client.post("/api/login", json={"code": "asha"}).is_success
            s = client.get("/api/state").json()
            assert s["hosted"] and not s["history"]
            if client is first:
                data = {
                    "token": s["question"]["token"],
                    "answer": "2/4",
                    "code": "KEEP",
                    "confirmed": True,
                }
                assert (
                    first.post(
                        "/api/attempt", json=dict(data, reason="Custom text")
                    ).status_code
                    == 400
                )
                assert first.post(
                    "/api/attempt", json=dict(data, reason=s["reasons"]["KEEP"])
                ).is_success
                first.post("/api/logout", json={})
                first.post("/api/login", json={"code": "asha"})
                assert first.get("/api/state").json()["status"] == "pending"
        assert len(store) == 2


def test_version_conflict(monkeypatch):
    def conflict(path, body, *, access, allow_overwrite, **kwargs):
        assert path.endswith("00000005.json")
        assert access == "private" and not allow_overwrite
        raise hosted.BlobError("conflict")

    monkeypatch.setattr(hosted.blob, "put_blob", conflict)
    token = hosted.visitor.set("synthetic")
    try:
        p = {"version": 4}
        with pytest.raises(main.HTTPException) as error:
            hosted.save(0, p)
        assert error.value.status_code == 409 and p["version"] == 4
    finally:
        hosted.visitor.reset(token)
