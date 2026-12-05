"""
Aoroa quiz migration tracker.

Tracks every Moodle quiz that has to move to Aoroa (Brightspace): who moved it, when, and
where it's up to. Serves the tick-off screen (/), The Crossing (/crossing) and a small JSON API.

Environment:
  DATABASE_URL  Postgres connection string (or sqlite:///path for local testing)
  TEAM_CODE     access code the team types in once per browser
  SEED_KEY      key that decrypts seed/quizzes.enc (the quiz list) on first start
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

HERE = Path(__file__).parent
DB_URL = os.environ.get("DATABASE_URL", "sqlite:///tracker.db")
TEAM_CODE = os.environ.get("TEAM_CODE", "")
SEED_KEY = os.environ.get("SEED_KEY", "")
STATUSES = {
    "todo": "Not started",
    "doing": "Being moved",
    "checking": "Checking",
    "done": "Done in Aoroa",
    "middle": "Moodle-in-the-middle",
    "dropped": "Not needed",
}
COOKIE = "qt_session"

# ---------------------------------------------------------------------------- db
IS_PG = DB_URL.startswith(("postgres://", "postgresql://"))


def connect():
    if IS_PG:
        import psycopg
        return psycopg.connect(DB_URL, autocommit=False)
    return sqlite3.connect(DB_URL.replace("sqlite:///", ""), check_same_thread=False)


def q(sql: str) -> str:
    return sql if IS_PG else sql.replace("%s", "?")


def run(sql: str, args=(), fetch=False, many=False):
    con = connect()
    try:
        cur = con.cursor()
        if many:
            cur.executemany(q(sql), args)
        else:
            cur.execute(q(sql), args)
        rows = cur.fetchall() if fetch else None
        cols = [d[0] for d in cur.description] if fetch and cur.description else []
        con.commit()
        return [dict(zip(cols, r)) for r in rows] if fetch else None
    finally:
        con.close()


def init_db():
    run("""CREATE TABLE IF NOT EXISTS quizzes (
        quiz_id TEXT PRIMARY KEY, paper TEXT, quiz TEXT, wave TEXT, needed_by TEXT, difficulty TEXT,
        auto_qs INTEGER, flagged_qs INTEGER, manual_qs INTEGER, random_slots INTEGER, untyped_qs INTEGER,
        hard_types TEXT, running_now TEXT, students_2026 INTEGER, hours REAL, hours_by_hand REAL,
        status TEXT DEFAULT 'todo', updated_by TEXT DEFAULT '', updated_at TEXT DEFAULT '', note TEXT DEFAULT '')""")
    run("""CREATE TABLE IF NOT EXISTS history (
        at TEXT, quiz_id TEXT, old_status TEXT, new_status TEXT, by_name TEXT)""")
    n = run("SELECT COUNT(*) AS n FROM quizzes", fetch=True)[0]["n"]
    if n == 0:
        seed()


def seed():
    enc = HERE / "seed" / "quizzes.enc"
    if not enc.exists() or not SEED_KEY:
        print("No seed loaded: seed/quizzes.enc or SEED_KEY missing", flush=True)
        return
    from cryptography.fernet import Fernet
    rows = json.loads(Fernet(SEED_KEY.encode()).decrypt(enc.read_bytes()))
    cols = ["quiz_id", "paper", "quiz", "wave", "needed_by", "difficulty", "auto_qs", "flagged_qs", "manual_qs",
            "random_slots", "untyped_qs", "hard_types", "running_now", "students_2026", "hours", "hours_by_hand"]
    run(f"INSERT INTO quizzes ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))})",
        [tuple(r.get(c) for c in cols) for r in rows], many=True)
    print(f"Seeded {len(rows)} quizzes", flush=True)


# ---------------------------------------------------------------------------- auth
def sign(value: str) -> str:
    return hmac.new((TEAM_CODE + "|qt").encode(), value.encode(), hashlib.sha256).hexdigest()


def authed(request: Request) -> bool:
    if not TEAM_CODE:
        return True
    tok = request.cookies.get(COOKIE, "")
    ts, _, sig = tok.partition(".")
    return bool(ts) and hmac.compare_digest(sig, sign(ts))


def need_auth(request: Request):
    if not authed(request):
        raise HTTPException(401, "Enter the team code first")


# ---------------------------------------------------------------------------- app
app = FastAPI(title="Aoroa quiz tracker", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.on_event("startup")
def _startup():
    for attempt in range(10):
        try:
            init_db()
            return
        except Exception as e:  # database may still be waking up
            print(f"DB not ready ({e}); retrying", flush=True)
            time.sleep(3)
    init_db()


@app.middleware("http")
async def headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


def page(name: str) -> HTMLResponse:
    return HTMLResponse((HERE / "static" / name).read_text(encoding="utf-8"))


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/")
def home(request: Request):
    return page("tracker.html") if authed(request) else page("login.html")


@app.get("/crossing")
def crossing(request: Request):
    return page("crossing.html") if authed(request) else RedirectResponse("/")


@app.post("/login")
def login(response: Response, body: dict = Body(...)):
    code = str(body.get("code", ""))
    if not TEAM_CODE or not hmac.compare_digest(code.strip(), TEAM_CODE):
        time.sleep(1)
        raise HTTPException(401, "That code isn't right")
    ts = str(int(time.time()))
    response.set_cookie(COOKIE, f"{ts}.{sign(ts)}", max_age=60 * 60 * 24 * 120, httponly=True,
                        secure=True, samesite="lax")
    return {"ok": True}


@app.get("/api/quizzes")
def quizzes(request: Request):
    need_auth(request)
    return JSONResponse(run("SELECT * FROM quizzes ORDER BY wave, needed_by, paper, quiz", fetch=True))


@app.post("/api/status")
def set_status(request: Request, body: dict = Body(...)):
    need_auth(request)
    ids = [str(i) for i in (body.get("quiz_ids") or [])][:500]
    status = str(body.get("status", ""))
    by = str(body.get("by", "")).strip()[:60] or "Someone"
    if status not in STATUSES or not ids:
        raise HTTPException(400, "Pick a status and at least one quiz")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    marks = ",".join(["%s"] * len(ids))
    old = run(f"SELECT quiz_id, status FROM quizzes WHERE quiz_id IN ({marks})", ids, fetch=True)
    changed = [(now, r["quiz_id"], r["status"], status, by) for r in old if r["status"] != status]
    if changed:
        run(f"UPDATE quizzes SET status=%s, updated_by=%s, updated_at=%s WHERE quiz_id IN ({marks})",
            [status, by, now, *ids])
        run("INSERT INTO history (at, quiz_id, old_status, new_status, by_name) VALUES (%s,%s,%s,%s,%s)",
            changed, many=True)
    return {"changed": len(changed)}


@app.post("/api/note")
def set_note(request: Request, body: dict = Body(...)):
    need_auth(request)
    run("UPDATE quizzes SET note=%s WHERE quiz_id=%s", [str(body.get("note", ""))[:500], str(body.get("quiz_id", ""))])
    return {"ok": True}


@app.get("/api/history")
def history(request: Request, limit: int = 40):
    need_auth(request)
    return run("""SELECT h.at, h.quiz_id, h.old_status, h.new_status, h.by_name, q.paper, q.quiz
                  FROM history h LEFT JOIN quizzes q ON q.quiz_id = h.quiz_id
                  ORDER BY h.at DESC LIMIT %s""", [max(1, min(limit, 500))], fetch=True)


@app.get("/api/export.csv")
def export(request: Request):
    need_auth(request)
    rows = run("SELECT * FROM quizzes ORDER BY wave, needed_by, paper, quiz", fetch=True)
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return StreamingResponse(iter(["﻿" + buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=quiz-progress.csv"})


@app.get("/api/statuses")
def statuses():
    return STATUSES
