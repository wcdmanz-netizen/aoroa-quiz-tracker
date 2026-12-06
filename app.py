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
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import aoroa_match
import jira_sync
from fastapi.middleware.cors import CORSMiddleware

HERE = Path(__file__).parent
DB_URL = os.environ.get("DATABASE_URL", "sqlite:///tracker.db")
TEAM_CODE = os.environ.get("TEAM_CODE", "")
SEED_KEY = os.environ.get("SEED_KEY", "")
# Key carried by the automatic Aoroa check: it can post check results and nothing else.
# Derived from the team code unless AOROA_TOKEN is set; changing either retires old copies.
AOROA_TOKEN = os.environ.get("AOROA_TOKEN") or (
    "aoroa-" + hmac.new((TEAM_CODE + "|aoroa-auto").encode(), b"v1", hashlib.sha256).hexdigest()[:32] if TEAM_CODE else "")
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
    run("""CREATE TABLE IF NOT EXISTS papers_jira (
        paper TEXT PRIMARY KEY, jira_key TEXT, jira_summary TEXT, jira_status TEXT, jira_category TEXT,
        assignee TEXT, reason TEXT, synced_at TEXT)""")
    run("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    run("CREATE TABLE IF NOT EXISTS snapshots (at TEXT PRIMARY KEY, moved INTEGER, w1_moved INTEGER)")
    n = run("SELECT COUNT(*) AS n FROM quizzes", fetch=True)[0]["n"]
    if n == 0:
        seed()
    if run("SELECT COUNT(*) AS n FROM papers_jira", fetch=True)[0]["n"] == 0:
        seed_jira()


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


def _decrypt(name: str):
    enc = HERE / "seed" / name
    if not enc.exists() or not SEED_KEY:
        return None
    from cryptography.fernet import Fernet
    return json.loads(Fernet(SEED_KEY.encode()).decrypt(enc.read_bytes()))


def save_jira(issues: list[dict], when: str, mode: str):
    papers = [r["paper"] for r in run("SELECT DISTINCT paper FROM quizzes", fetch=True)]
    matched = jira_sync.match(papers, issues)
    run("DELETE FROM papers_jira")
    run("""INSERT INTO papers_jira (paper, jira_key, jira_summary, jira_status, jira_category, assignee, reason, synced_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        [(p, m["key"], m["summary"], m["status"], m["category"], m["assignee"], m["reason"], when)
         for p, m in matched.items()], many=True)
    for k, v in (("jira_mode", mode), ("jira_synced_at", when), ("jira_issue_count", str(len(issues)))):
        run("DELETE FROM meta WHERE k=%s", [k])
        run("INSERT INTO meta (k, v) VALUES (%s,%s)", [k, v])
    print(f"Jira {mode}: {len(matched)} of {len(papers)} papers linked", flush=True)


def seed_jira():
    snap = _decrypt("jira_snapshot.enc")
    if snap:
        save_jira(snap["issues"], snap["taken"], "snapshot")


MOVED = ("checking", "done", "middle")          # in Aoroa (or deliberately left in Moodle) as far as students go
W1_DUE = datetime(2027, 1, 31, 23, 59, tzinfo=timezone.utc)


def counts():
    rows = run("SELECT status, wave FROM quizzes WHERE status != 'dropped'", fetch=True)
    w1 = [r for r in rows if (r["wave"] or "").startswith("1.")]
    return {"live": len(rows), "moved": sum(r["status"] in MOVED for r in rows),
            "w1": len(w1), "w1_moved": sum(r["status"] in MOVED for r in w1)}


def snapshot(reset: bool = False):
    if reset:
        run("DELETE FROM snapshots")
    c = counts(); now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run("INSERT INTO snapshots (at, moved, w1_moved) VALUES (%s,%s,%s) ON CONFLICT (at) DO NOTHING", [now, c["moved"], c["w1_moved"]])


def forecast() -> dict:
    """Pace from snapshots (the first Aoroa check is the baseline, so past work doesn't inflate it)."""
    now = datetime.now(timezone.utc)
    snaps = run("SELECT at, moved, w1_moved FROM snapshots ORDER BY at", fetch=True)
    if not snaps or (now - datetime.fromisoformat(snaps[-1]["at"])).total_seconds() > 86400:
        snapshot(); snaps = run("SELECT at, moved, w1_moved FROM snapshots ORDER BY at", fetch=True)
    c = counts()
    w1_left, left = c["w1"] - c["w1_moved"], c["live"] - c["moved"]
    weeks_to_due = max(0.0, (W1_DUE - now).total_seconds() / 604800)
    out = {**c, "w1_left": w1_left, "left": left, "weeks_to_w1": round(weeks_to_due, 1),
           "needed_per_week": round(w1_left / weeks_to_due, 1) if weeks_to_due > 0 else None,
           "pace_per_week": None, "w1_finish": None, "all_finish": None, "since": None}
    recent = [s for s in snaps if (now - datetime.fromisoformat(s["at"])).days <= 28]
    base = recent[0] if recent else snaps[0]
    days = (now - datetime.fromisoformat(base["at"])).total_seconds() / 86400
    if days >= 3:
        pace = (c["moved"] - base["moved"]) / days * 7
        out["pace_per_week"], out["since"] = round(pace, 1), base["at"]
        if pace > 0:
            out["w1_finish"] = (now + timedelta(weeks=w1_left / pace)).date().isoformat()
            out["all_finish"] = (now + timedelta(weeks=left / pace)).date().isoformat()
    return out


_sync_lock = threading.Lock()


def maybe_sync_jira(force: bool = False):
    """Read-only refresh from Jira at most every 15 minutes, in the background."""
    if not (jira_sync.JIRA_EMAIL and jira_sync.JIRA_TOKEN):
        return
    meta = {r["k"]: r["v"] for r in run("SELECT k, v FROM meta", fetch=True)}
    last = meta.get("jira_synced_at", "") if meta.get("jira_mode") == "live" else ""
    if not force and last and (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() < 900:
        return
    if not _sync_lock.acquire(blocking=False):
        return

    def work():
        try:
            issues = jira_sync.fetch_issues()
            save_jira(issues, datetime.now(timezone.utc).isoformat(timespec="seconds"), "live")
        except Exception as e:
            print(f"Jira sync failed: {e}", flush=True)
        finally:
            _sync_lock.release()
    threading.Thread(target=work, daemon=True).start()


# ---------------------------------------------------------------------------- auth
def sign(value: str) -> str:
    return hmac.new((TEAM_CODE + "|qt").encode(), value.encode(), hashlib.sha256).hexdigest()


def authed(request: Request) -> bool:
    if not TEAM_CODE:
        return True
    tok = request.cookies.get(COOKIE, "")
    ts, _, sig = tok.partition(".")
    return bool(ts) and hmac.compare_digest(sig, sign(ts))


def need_auth(request: Request, header_ok: bool = False):
    if header_ok:
        h = request.headers.get("x-team-code", "").strip()
        if (TEAM_CODE and hmac.compare_digest(h, TEAM_CODE)) or (AOROA_TOKEN and hmac.compare_digest(h, AOROA_TOKEN)):
            return
    if not authed(request):
        raise HTTPException(401, "Enter the team code first")


# ---------------------------------------------------------------------------- app
app = FastAPI(title="Aoroa quiz tracker", docs_url=None, redoc_url=None, openapi_url=None)
AOROA_ORIGIN = os.environ.get("AOROA_ORIGIN", "https://aoroa.otago.ac.nz")
# Only the Aoroa check page (running inside Aoroa) may call across sites, and only /api/aoroa.
app.add_middleware(CORSMiddleware, allow_origins=[AOROA_ORIGIN], allow_methods=["POST"],
                   allow_headers=["Content-Type", "X-Team-Code"], allow_credentials=False)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.on_event("startup")
def _startup():
    for attempt in range(10):
        try:
            init_db()
            maybe_sync_jira(force=True)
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


@app.get("/convert")
def convert_page(request: Request):
    # Conversion runs in the browser (Pyodide); the Moodle export never reaches this server.
    return page("convert.html") if authed(request) else RedirectResponse("/")


CONVERTER_FILES = {"cc_package.py", "moodle2bs.py"}


@app.get("/converter/{name}")
def converter_file(name: str, request: Request):
    need_auth(request)
    if name not in CONVERTER_FILES:
        raise HTTPException(404)
    return Response((HERE / "converter" / name).read_text(encoding="utf-8"), media_type="text/plain; charset=utf-8")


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


@app.post("/api/aoroa")
def aoroa_check(request: Request, body: dict = Body(...)):
    """Compare quizzes found in Aoroa with the tracker. apply=false previews; apply=true moves statuses forward."""
    need_auth(request, header_ok=True)
    rows = [r for r in (body.get("rows") or []) if isinstance(r, dict)][:20000]
    target = body.get("status", "checking")
    if target not in ("checking", "done"):
        raise HTTPException(400, "Status must be checking or done")
    by = str(body.get("by", "")).strip()[:60] or "Aoroa check"
    quizzes = run("SELECT quiz_id, paper, quiz, status FROM quizzes", fetch=True)
    jira = {r["paper"]: r for r in run("SELECT paper, jira_summary FROM papers_jira", fetch=True)}
    m = aoroa_match.match(quizzes, jira, rows)
    props = aoroa_match.proposals(m["found"], target)
    changed = 0
    if body.get("apply") and props:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for st in ("doing", "checking", "done"):
            ids = [x["quiz_id"] for x in props if x["new_status"] == st]
            for i in range(0, len(ids), 400):
                part = ids[i:i + 400]; marks = ",".join(["%s"] * len(part))
                run(f"UPDATE quizzes SET status=%s, updated_by=%s, updated_at=%s WHERE quiz_id IN ({marks})", [st, by, now, *part])
        run("INSERT INTO history (at, quiz_id, old_status, new_status, by_name) VALUES (%s,%s,%s,%s,%s)",
            [(now, x["quiz_id"], x["status"], x["new_status"], by) for x in props], many=True)
        changed = len(props)
        summary = f"{len(m['found'])} found in Aoroa, {changed} moved forward"
        first = not run("SELECT v FROM meta WHERE k='aoroa_checked_at'", fetch=True)
        if first:
            run("INSERT INTO meta (k, v) VALUES (%s,%s)", ["aoroa_first_at", now])
        snapshot(reset=first)       # the first check records past work as the starting line, not as pace
        for k, v in (("aoroa_checked_at", now), ("aoroa_summary", summary)):
            run("DELETE FROM meta WHERE k=%s", [k]); run("INSERT INTO meta (k, v) VALUES (%s,%s)", [k, v])
    return {"offerings": m["offerings"], "found": len(m["found"]), "will_change": len(props), "changed": changed,
            "by_status": {s: sum(1 for x in props if x["new_status"] == s) for s in ("doing", "checking", "done")},
            "changes": props[:400], "extra": m["extra"][:300], "extra_count": len(m["extra"]),
            "unmatched_offerings": m["unmatched_offerings"], "unmatched_offering_count": m["unmatched_offering_count"],
            "close_names": sum(1 for x in m["found"] if x["how"] == "close name")}


@app.get("/dashboard")
def dashboard(request: Request):
    return page("dashboard.html") if authed(request) else RedirectResponse("/")


@app.get("/api/progress")
def progress(request: Request):
    """Daily progress line (from snapshots) and moves per day (from history), for the dashboard."""
    need_auth(request)
    snaps = run("SELECT at, moved, w1_moved FROM snapshots ORDER BY at", fetch=True)
    daily = {}
    for s_ in snaps:
        daily[s_["at"][:10]] = {"day": s_["at"][:10], "moved": s_["moved"], "w1_moved": s_["w1_moved"]}
    c = counts(); today = datetime.now(timezone.utc).date().isoformat()
    daily[today] = {"day": today, "moved": c["moved"], "w1_moved": c["w1_moved"]}
    hist = run("SELECT at, new_status, by_name FROM history ORDER BY at DESC LIMIT 5000", fetch=True)
    per_day = {}
    for h in hist:
        if h["new_status"] in MOVED:
            d = per_day.setdefault(h["at"][:10], {"day": h["at"][:10], "team": 0, "aoroa": 0})
            d["aoroa" if "Aoroa check" in (h["by_name"] or "") else "team"] += 1
    meta = {r["k"]: r["v"] for r in run("SELECT k, v FROM meta", fetch=True)}
    return {"line": sorted(daily.values(), key=lambda x: x["day"]), "per_day": sorted(per_day.values(), key=lambda x: x["day"])[-42:],
            "baseline": meta.get("aoroa_first_at", ""), "auto_check": bool(AOROA_TOKEN)}


@app.get("/aoroa-check.html")
def aoroa_page(request: Request, auto: int = 0):
    """The Aoroa check page, filled in with the course names to look for. Upload it to a sandbox course in Aoroa."""
    need_auth(request)
    quizzes = run("SELECT DISTINCT paper FROM quizzes", fetch=True)
    jira = {r["paper"]: r for r in run("SELECT paper, jira_summary FROM papers_jira", fetch=True)}
    targets = sorted(aoroa_match.paper_targets([r["paper"] for r in quizzes], jira))
    base = str(request.base_url).rstrip("/")
    html = (HERE / "static" / "aoroa_check.html").read_text()
    token = AOROA_TOKEN if (auto and AOROA_TOKEN) else ""
    html = (html.replace("__TARGETS__", json.dumps(targets)).replace("__TRACKER__", json.dumps(base))
            .replace("__AUTO_TOKEN__", json.dumps(token)))
    return Response(html, media_type="text/html",
                    headers={"Content-Disposition": f'attachment; filename="aoroa-quiz-check{"-auto" if token else ""}.html"'})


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


@app.get("/track")
def track(request: Request):
    return page("track.html") if authed(request) else RedirectResponse("/")


@app.get("/api/papers")
def papers(request: Request):
    need_auth(request)
    maybe_sync_jira()
    qs = run("SELECT paper, status, wave, needed_by, hours FROM quizzes", fetch=True)
    jira = {r["paper"]: r for r in run("SELECT * FROM papers_jira", fetch=True)}
    out = {}
    for q in qs:
        p = out.setdefault(q["paper"], {"paper": q["paper"], "quizzes": 0, "hours": 0.0, "first_needed": "",
                                        "waves": {}, "status": {k: 0 for k in STATUSES}})
        p["quizzes"] += 1
        p["hours"] += float(q["hours"] or 0)
        p["status"][q["status"]] = p["status"].get(q["status"], 0) + 1
        p["waves"][q["wave"]] = p["waves"].get(q["wave"], 0) + 1
        if q["needed_by"] and (not p["first_needed"] or q["needed_by"] < p["first_needed"]):
            p["first_needed"] = q["needed_by"]
    for p in out.values():
        j = jira.get(p["paper"])
        p["jira"] = {k: j[k] for k in ("jira_key", "jira_summary", "jira_status", "jira_category", "assignee", "reason")} if j else None
        p["hours"] = round(p["hours"], 1)
    meta = {r["k"]: r["v"] for r in run("SELECT k, v FROM meta", fetch=True)}
    return {"forecast": forecast(), "aoroa": {"checked_at": meta.get("aoroa_checked_at", ""), "summary": meta.get("aoroa_summary", "")},
            "papers": sorted(out.values(), key=lambda x: (x["first_needed"] or "9", x["paper"])),
            "jira": {"mode": meta.get("jira_mode", "none"), "synced_at": meta.get("jira_synced_at", ""),
                     "site": jira_sync.JIRA_SITE}}


@app.get("/api/statuses")
def statuses():
    return STATUSES
