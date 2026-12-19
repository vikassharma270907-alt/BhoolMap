"""Serverless demo storage. Each state transition creates a new private version."""

import json
import threading
import time
from collections import deque
from contextvars import ContextVar

from fastapi import HTTPException
from vercel.blob import sync as blob
from vercel.blob.errors import BlobError

visitor = ContextVar("visitor")
traffic = {}
guard = threading.Lock()


def limit(key, cap):
    now = time.monotonic()
    with guard:
        if len(traffic) > 4096:
            for name in list(traffic):
                if traffic[name][-1] < now - 60:
                    del traffic[name]
        events = traffic.setdefault(key, deque())
        while events and events[0] < now - 60:
            events.popleft()
        if len(events) >= cap:
            raise HTTPException(
                429, "Demo traffic limit reached. Try again in a minute."
            )
        events.append(now)


def prefix(i):
    return f"classrooms/{visitor.get()}/{i}/"


def read(i, factory):
    try:
        latest = max(
            (item.pathname for item in blob.query_blobs(prefix=prefix(i))), default=None
        )
        if latest is None:
            p = factory("bm_" + visitor.get())
            p["version"] = 0
            return p
        return json.loads(blob.get_blob(latest, access="private").body)
    except BlobError as e:
        print("Classroom read failed", type(e).__name__)
        raise HTTPException(503, "Notebook unavailable. Please reload.") from None


def save(i, p):
    version = p["version"] + 1
    body = json.dumps(dict(p, version=version)).encode()
    try:
        blob.put_blob(
            f"{prefix(i)}{version:08d}.json",
            body,
            access="private",
            allow_overwrite=False,
            add_random_suffix=False,
            content_type="application/json",
        )
    except BlobError as e:
        print("Classroom write failed", type(e).__name__)
        raise HTTPException(
            409, "Notebook changed or unavailable. Reload before retrying."
        ) from None
    p["version"] = version
