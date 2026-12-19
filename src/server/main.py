"""Local, single-worker synthetic classroom."""

import json
import os
import secrets
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from geniffy import GeniffyError
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.app.bank import QUESTIONS, REASONS, choose, grade
from src.memory import live

SYNC_ERRORS = (
    GeniffyError,
    OSError,
    ValueError,
    RuntimeError,
    KeyError,
    TypeError,
)

load_dotenv(".env")
RUN = os.getenv("BHOOLMAP_RUN") or "class"
if not RUN.isalnum() or len(RUN) > 32:
    raise ValueError("Use a short alphanumeric run name")
DB = Path(".local") / (RUN + ".db")
NAMES = ["Asha", "Rafi", "Mita"]
TEACHER = os.getenv("BHOOLMAP_TEACHER_CODE") or "chalk"
UI = Path("src/app")
locks = {i: threading.RLock() for i in range(10)}


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def read(i):
    with closing(sqlite3.connect(DB)) as db:
        return json.loads(
            db.execute("select data from profiles where id=?", (i,)).fetchone()[0]
        )


def save(i, p):
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("update profiles set data=? where id=?", (json.dumps(p), i))


def init():
    DB.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute(
            "create table if not exists profiles(id integer primary key,data text)"
        )
        batch = "bm_" + uuid4().hex[:16]
        for i in range(len(NAMES)):
            p = {
                "batch": batch,
                "space": batch + "_" + uuid4().hex[:10],
                "history": [],
                "jobs": [],
                "active": None,
                "streak": 0,
                "index": 0,
                "token": None,
                "status": "ready",
                "synced": None,
                "finished": False,
            }
            db.execute("insert or ignore into profiles values(?,?)", (i, json.dumps(p)))


def enqueue(p, kind, text, **extra):
    p["jobs"].append(dict(event=uuid4().hex, kind=kind, text=text, **extra))
    p.update(status="pending", token=None)


def process(i):
    with locks[i]:
        p = read(i)
        if not p["jobs"] or p["status"] != "pending" or p.get("busy"):
            return
        p["busy"] = True
        save(i, p)
    try:
        while p["jobs"]:
            job = p["jobs"][0]
            space = p["space"]
            if job["kind"] == "correct":
                live.correct(space, job["target"], job["disputed"])
                p.update(active=None, finished=not job["disputed"], index=0, streak=0)
            else:
                if "source" not in job:
                    job["source"] = live.write(space, job["event"], job["text"])
                    save(i, p)
                live.wait(space, job["source"])
                if job["kind"] == "assign":
                    mid = live.verify(space, job["source"])
                    p["active"] = dict(job["evidence"], mid=mid, source=job["source"])
            p.setdefault("receipts", []).append(job)
            p["jobs"].pop(0)
            p["synced"] = now()
            save(i, p)
        p.update(status="ready", error=None)
    except SYNC_ERRORS as exc:
        p.update(status="retry", error=type(exc).__name__)
    finally:
        with locks[i]:
            p["busy"] = False
            save(i, p)


@asynccontextmanager
async def lifespan(app):
    init()
    with ThreadPoolExecutor(max_workers=4) as pool:
        app.state.pool = pool
        for i in range(len(NAMES)):
            p = read(i)
            if p["jobs"]:
                p["busy"] = False
                save(i, p)
                pool.submit(process, i)
            elif p["status"] == "pending":
                # The last receipt may have committed before shutdown.
                p.update(status="ready", busy=False, error=None)
                save(i, p)
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=secrets.token_hex(32),
    same_site="strict",
    max_age=7200,
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


@app.middleware("http")
async def headers(request: Request, call_next):
    if request.method == "POST" and (
        request.headers.get("sec-fetch-site") == "cross-site"
        or not request.headers.get("content-type", "").startswith("application/json")
    ):
        return JSONResponse({"detail": "Use a same-site JSON request."}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
    )
    return response


@app.get("/")
def home():
    return FileResponse(UI / "index.html")


@app.get("/static/{file}")
def asset(file: str):
    if file not in ("app.js", "style.css"):
        raise HTTPException(404)
    return FileResponse(UI / file)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=100)


class Token(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str


class Attempt(Token):
    answer: str = Field(default="", max_length=48)
    code: str = Field(default="", max_length=12)
    reason: str = Field(default="", max_length=300)
    confirmed: bool = False


@app.post("/api/login")
def login(request: Request, data: Login):
    code = data.code.strip()
    names = [n.lower() for n in NAMES]
    if code.lower() in names:
        i = names.index(code.lower())
    elif code == TEACHER:
        i = -1
    else:
        raise HTTPException(401, "Check your demo code.")
    request.session.clear()
    request.session.update(i=i, sid=uuid4().hex)
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


def owner(request):
    i = request.session.get("i")
    if i is None or i < 0:
        raise HTTPException(403, "Learner session required.")
    return i


def check(request, p, token):
    if (
        not token
        or p["token"] != token
        or p.get("sid") != request.session["sid"]
        or p["status"] != "ready"
    ):
        raise HTTPException(409, "This exercise has changed. Reload to continue.")


@app.get("/api/state")
def state(request: Request):
    if "i" not in request.session:
        return {"name": None}
    if request.session["i"] == -1:
        return teacher()
    i = owner(request)
    with locks[i]:
        p = read(i)
        result = {
            "name": NAMES[i],
            "teacher": False,
            "status": p["status"],
            "history": p["history"][::-1],
            "streak": p["streak"],
            "reasons": REASONS,
            "active": None,
        }
        if p["status"] != "ready":
            return result
        active = p["active"]
        try:
            live.recall(p["space"], active)
        except SYNC_ERRORS:
            p.update(status="retry", token=None)
            save(i, p)
            return dict(result, status="retry")
        q = choose(
            active["code"] if active else ("neutral" if p["finished"] else None),
            p["index"],
        )
        if not p["token"] or p.get("sid") != request.session["sid"]:
            p.update(token=uuid4().hex, sid=request.session["sid"], qid=q.id)
            save(i, p)
        if active:
            result["active"] = {
                k: active[k] for k in ("day", "reason", "answer", "code")
            }
        return dict(
            result,
            question={
                "id": q.id,
                "expression": q.expression,
                "prompt": q.prompt,
                "svg": q.svg,
                "token": p["token"],
            },
        )


@app.post("/api/retry")
def retry(request: Request):
    i = owner(request)
    with locks[i]:
        p = read(i)
        if p["status"] == "retry":
            p["status"] = "pending" if p["jobs"] else "ready"
            save(i, p)
            if p["jobs"]:
                app.state.pool.submit(process, i)
    return {"ok": True}


@app.post("/api/hint")
def hint(request: Request, data: Token):
    i = owner(request)
    with locks[i]:
        p = read(i)
        check(request, p, data.token)
        try:
            note = live.recall(p["space"], p["active"])
        except SYNC_ERRORS:
            raise HTTPException(503, "Lesson unavailable. Try again.") from None
        p["hinted"] = True
        save(i, p)
        return {"note": note, "hint": QUESTIONS[p["qid"]].hint}


def evidence(data):
    code = data.code
    reason = data.reason.strip()
    if code and (
        code not in REASONS
        or not data.confirmed
        or not reason
        or any(reason == v and k != code for k, v in REASONS.items())
    ):
        raise HTTPException(400, "Confirm the matching explanation or choose unsure.")
    return code, reason


def assign(p, item):
    enqueue(
        p,
        "assign",
        live.recommendation(item["code"]),
        evidence={k: item[k] for k in ("code", "answer", "reason", "day", "attempt")},
    )
    p.update(index=0, streak=0)


@app.post("/api/attempt")
def attempt(request: Request, data: Attempt):
    i = owner(request)
    with locks[i]:
        p = read(i)
        check(request, p, data.token)
        q = QUESTIONS[p["qid"]]
        try:
            correct = grade(q.id, data.answer)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        code, reason = evidence(data)
        if q.id != "initial" and code:
            raise HTTPException(400, "Use the assigned exercise.")
        if correct and code:
            raise HTTPException(400, "That answer is correct. Clear the mistake label.")
        item = {
            "day": now(),
            "expression": q.expression,
            "answer": data.answer,
            "reason": reason,
            "correct": correct,
            "code": code,
            "qid": q.id,
            "attempt": data.token,
            "hinted": p.pop("hinted", False),
        }
        p["history"].append(item)
        enqueue(
            p,
            "attempt",
            f"On {item['day']} I answered {q.expression} with {data.answer}. Result: {'correct' if correct else 'incorrect'}. My explanation: {reason or 'unclassified'}. Hint used: {item['hinted']}.",
            attempt=data.token,
        )
        if q.id == "initial":
            if code:
                assign(p, item)
            elif correct:
                p["finished"] = True
        elif p["active"]:
            p["index"] += 1
            if not correct or item["hinted"]:
                p.update(streak=0, previous=None)
            elif p["streak"] == 0 or q.id != p.get("previous"):
                p["streak"] += 1
                p["previous"] = q.id
            if p["streak"] >= 2:
                active = p["active"]
                enqueue(
                    p,
                    "threshold",
                    f"On {now()} I completed two different unaided fraction checks for {active['code']}. This is a practice threshold.",
                )
                enqueue(p, "correct", "", target=active, disputed=False)
        save(i, p)
        app.state.pool.submit(process, i)
    return {"ok": True}


@app.post("/api/dispute")
def dispute(request: Request, data: Attempt):
    i = owner(request)
    with locks[i]:
        p = read(i)
        check(request, p, data.token)
        active = p["active"]
        if not active:
            raise HTTPException(409, "No active explanation.")
        code, reason = evidence(data)
        if code == active["code"]:
            raise HTTPException(400, "Choose a different explanation or unsure.")
        item = {
            "day": now(),
            "expression": "Updated explanation",
            "answer": active["answer"],
            "reason": reason,
            "correct": None,
            "code": code,
            "attempt": data.token,
            "replaces": active["attempt"],
        }
        p["history"].append(item)
        p["hinted"] = False
        enqueue(
            p,
            "dispute",
            f"On {item['day']} I disputed my explanation for {active['answer']}. My revised reasoning: {reason or 'unclassified'}.",
            attempt=data.token,
        )
        enqueue(p, "correct", "", target=active, disputed=True)
        if code:
            assign(p, item)
        save(i, p)
        app.state.pool.submit(process, i)
    return {"ok": True}


def teacher():

    activities = {
        "KEEP": "Align thirds and sixths. Split each third into two sixths before counting.",
        "SCALE": "Fold a half into quarters. Ask why both the shaded count and total double.",
        "ADD": "Mark 1/4 and 2/4 on a line. Could 2/8 be farther right than 1/4?",
    }
    profiles = [read(i) for i in range(len(NAMES))]
    synced = [p["synced"] for p in profiles if p["synced"]]
    ready = [p for p in profiles if p["status"] == "ready"]
    rows = []
    for code, activity in activities.items():
        count = sum(1 for p in ready if p["active"] and p["active"]["code"] == code)
        if count:
            rows.append({"code": code, "count": count, "activity": activity})
    rows.sort(key=lambda row: -row["count"])
    return {
        "name": "Teacher",
        "teacher": True,
        "status": "ready",
        "rows": rows,
        "total": len(profiles),
        "pending": len(profiles) - len(ready),
        "synced": max(synced, default=None),
    }
