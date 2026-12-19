"""Additional live check for a changed answer and a synthetic alias."""

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.app.bank import REASONS
from src.server import main
from tests.evaluate_live import post, returned


def run():
    alias = "River"
    db = Path(".local/change.db")
    with (
        patch.object(main, "DB", db),
        patch.object(main, "NAMES", [alias]),
        patch("tests.evaluate_live.NAMES", [alias]),
        TestClient(main.app) as client,
    ):
        row = {}
        s = returned(client, 0, row)
        if not s["history"]:
            post(
                client,
                "attempt",
                token=s["question"]["token"],
                answer="3/7",
                code="ADD",
                reason=REASONS["ADD"],
                confirmed=True,
            )
            s = returned(client, 0, row)
        if len(s["history"]) == 1:
            assert s["question"]["id"] == "ADD1"
            print("Verified original ADD route", flush=True)
            post(
                client,
                "dispute",
                token=s["question"]["token"],
                code="KEEP",
                reason=REASONS["KEEP"],
                confirmed=True,
            )
            s = returned(client, 0, row)
        assert s["question"]["id"] == "KEEP1"
        assert s["history"][-1]["reason"] == REASONS["ADD"]
        assert s["history"][-1]["answer"] == "3/7"
        print("Verified KEEP replacement and preserved history")


if __name__ == "__main__":
    run()
