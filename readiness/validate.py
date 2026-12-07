#!/usr/bin/env python3
"""Check that a paper's 2027 Brightspace (Aoroa) course faithfully replicates last year's MedMoodle course.

    python validate.py 2027d4_Surg          # writes data/validation/2027d4_Surg.md and .json, prints a summary

Moodle is the source of truth. Reads data/validate_moodle_<code>.json and data/validate_aoroa_<code>.json, which
validate_collect.js saves (collectMoodle in a MedMoodle tab, collectAoroa in an Aoroa tab).

Every check is PASS, FAIL (wrong or missing: fix before sign-off), HAND (only a person can do or confirm it) or INFO.
Quizzes stay in MedMoodle (Med rule), so a quiz is checked twice: its MedMoodle 2027 copy against the 2026 quiz, and
its Aoroa link (placed, hidden, same dates, grade item) against both.
"""
import html, json, re, sys
from datetime import datetime, timedelta
from pathlib import Path

DATA = Path(__file__).parent / "data"
SHIFT = timedelta(days=364)          # the Aoroa course copy moves dates 364 days, keeping the weekday
SLACK = timedelta(hours=1)           # daylight saving can move a local time by an hour across the year
SKIP = re.compile(r"\bTEST\b|DO NOT USE", re.I)
SETTINGS = ["grade", "attempts", "grademethod", "timelimit[number]", "timelimit[timeunit]", "overduehandling", "navmethod",
            "shuffleanswers", "preferredbehaviour", "questionsperpage", "questions", "reviewOptions", "browsersecurity", "subnet",
            "completion", "gradepass", "decimalpoints"]


# MedMoodle external tool types and the Aoroa link that replaces them (normalised title, display name).
LTI_EQUIV = {"3": ("echovideo section", "the EchoVideo Section link"), "2": ("ereserve", "the eReserve link")}


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(s or "").lower()).strip()


def when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def same_time(a, b):
    a, b = when(a), when(b)
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= SLACK)


def shifted(a, b):
    a, b = when(a), when(b)
    return (a is None and b is None) or (a is not None and b is not None and abs(a + SHIFT - b) <= SLACK)


def nz(s):
    if not s:
        return "none"
    t = when(s) + timedelta(hours=13 if when(s).month in (1, 2, 3, 10, 11, 12) else 12)  # NZDT / NZST, near enough for a report
    return t.strftime("%-d %b %Y %H:%M") if sys.platform != "win32" else t.strftime("%#d %b %Y %H:%M")


def restriction(js, groups):
    """Moodle availability JSON in words, naming groups."""
    if not js:
        return ""
    try:
        a = json.loads(js)
    except ValueError:
        return js
    names = {g["id"]: g["name"] for g in groups}
    parts = []
    for c in a.get("c", []):
        if c.get("type") == "group":
            parts.append(f"in group {names.get(c.get('id'), c.get('id'))}" if c.get("id") else "in any group")
        elif c.get("type") == "date":
            parts.append(f"date {c.get('d')} {datetime.fromtimestamp(c.get('t', 0)).date()}")
        else:
            parts.append(c.get("type", "condition"))
    neg = a.get("op", "&").startswith("!")
    return ("NOT " if neg else "") + (" or " if "|" in a.get("op", "") else " and ").join(parts) + ("" if a.get("show", a.get("showc")) else " (hidden otherwise)")


def validate(code):
    m = json.loads((DATA / f"validate_moodle_{code}.json").read_text(encoding="utf-8"))
    a = json.loads((DATA / f"validate_aoroa_{code}.json").read_text(encoding="utf-8"))
    src, tgt = m["source"], m["target"]
    rows = []

    def check(item, what, status, detail=""):
        rows.append({"item": item, "check": what, "status": status, "detail": detail})

    tools = {t["name"]: t["uuid"] for t in tgt["tools"]}
    links = {l["uuid"]: l for l in a["links"] if l["uuid"]}
    topic_by_link = {t["toolItemId"]: t for t in a["topics"] if t["toolItemId"]}
    grades = {norm(g["name"]): g for g in a["grades"]}
    aoroa_groups = a.get("groups", [])

    # ---- quizzes ----
    for q in [c for c in src["cms"] if c["module"] == "quiz"]:
        name, s26 = q["name"], q.get("quiz") or {}
        if SKIP.search(name):
            check(name, "Not migrated", "INFO", "Marked TEST / DO NOT USE in Moodle 2026.")
            continue
        if not q["visible"]:
            check(name, "Not migrated", "INFO", "Hidden from students in Moodle 2026, so not moved.")
            continue
        c27 = next((c for c in tgt["cms"] if c["module"] == "quiz" and c["name"] == name), None)
        if not c27:
            check(name, "Copied into MedMoodle 2027", "FAIL", "No quiz with this name in the 2027 course.")
            continue
        s27 = c27.get("quiz") or {}
        check(name, "Copied into MedMoodle 2027", "PASS", f"cmid {c27['id']}")
        check(name, "Hidden in MedMoodle 2027", "PASS" if not c27["visible"] else "FAIL", "" if not c27["visible"] else "Visible to students now.")
        diffs = [f"{k}: {s26.get(k)} → {s27.get(k)}" for k in SETTINGS if k in s26 and s26.get(k) != s27.get(k)]
        check(name, "Settings match (marks, attempts, time limit, questions, review, grading)", "FAIL" if diffs else "PASS",
              "; ".join(diffs) or f"{s27.get('grade')} marks, {s27.get('attempts')} attempt(s) (0 = unlimited), {s27.get('questions')} questions")
        for k, label in (("timeopen", "Opens"), ("timeclose", "Closes")):
            ok = shifted(s26.get(k), s27.get(k))
            check(name, f"{label} one year on (364 days)", "PASS" if ok else "FAIL", f"2026 {nz(s26.get(k))} → 2027 {nz(s27.get(k))}")
        r26, r27 = s26.get("availabilityconditionsjson", ""), s27.get("availabilityconditionsjson", "")
        if r26 or r27:
            check(name, "Release conditions match", "PASS" if r26 == r27 else "FAIL",
                  f"2026: {restriction(r26, src['groups']) or 'none'}; 2027: {restriction(r27, tgt['groups']) or 'none'}."
                  + ("" if r26 == r27 else " Groups don't come across in a Moodle import: recreate the restriction, here or as an Aoroa release condition."))
        else:
            check(name, "Release conditions match", "PASS", "None in either year.")
        if s27.get("password") == "set":
            check(name, "Password changed for 2027", "HAND", "The copy keeps last year's password. Set a new one in MedMoodle 2027.")
        if s26.get("gradecat") != s27.get("gradecat"):
            check(name, "MedMoodle grade category", "INFO", f"{s26.get('gradecat')} → {s27.get('gradecat')} (the gradebook isn't imported).")
        uuid = tools.get(name)
        check(name, "Published as an LTI tool", "PASS" if uuid else "FAIL", uuid or "Not in Published as LTI tools.")
        link = links.get(uuid)
        check(name, "Aoroa link created", "PASS" if link else "FAIL", f"link {link['id']}" if link else "No Aoroa LTI link launches this tool.")
        if not link:
            continue
        t = topic_by_link.get(link["id"])
        if not t:
            check(name, "Placed in Aoroa Content", "HAND", "Add Existing → External Tool Activity → pick the link, then hide it.")
            continue
        check(name, "Placed in Aoroa Content", "PASS", " › ".join(t["path"]))
        check(name, "Hidden in Aoroa", "PASS" if t["hidden"] else "FAIL", "" if t["hidden"] else "Students can see the link now.")
        ok = same_time(s27.get("timeopen"), t.get("start")) and same_time(s27.get("timeclose"), t.get("end"))
        check(name, "Aoroa dates match MedMoodle 2027", "PASS" if ok else "FAIL",
              f"Moodle {nz(s27.get('timeopen'))}–{nz(s27.get('timeclose'))}; Aoroa {nz(t.get('start'))}–{nz(t.get('end'))}")
        g = grades.get(norm(name)) or next((v for k, v in grades.items() if norm(name).startswith(k) or k.startswith(norm(name))), None)
        if not g:
            check(name, "Aoroa grade item", "FAIL", "No grade item with this name.")
        else:
            mx = float(s27.get("grade") or 0)
            check(name, "Aoroa grade item worth the same", "PASS" if abs((g["max"] or 0) - mx) < 1e-6 else "FAIL", f"{g['name']}: {g['max']} (Moodle {mx:g})")
            linked = g["id"] in (t.get("gradeItemIds") or [])
            check(name, "Link attached to the grade item (marks come back)", "PASS" if linked else "HAND",
                  "" if linked else f"Edit the activity → Assessment → choose existing grade item \"{g['name']}\". Don't press + Grade Item.")
        if r26 and not aoroa_groups:
            check(name, "Aoroa groups for the release condition", "HAND", "The Aoroa course has no groups yet, so this quiz can't be limited to one group there.")

    # ---- assignments → Aoroa assignment folders ----
    folders = {norm(f["name"]): f for f in a["folders"]}
    for c in [c for c in src["cms"] if c["module"] == "assign"]:
        name, s = c["name"], c.get("assign") or {}
        f = folders.get(norm(name))
        if not f:
            check(name, "Assignment folder in Aoroa", "FAIL", "No folder with this name.")
            continue
        check(name, "Assignment folder in Aoroa", "PASS", f"folder {f['id']}")
        check(name, "Due date one year on", "PASS" if shifted(s.get("duedate"), f["due"]) else "FAIL", f"2026 {nz(s.get('duedate'))} → Aoroa {nz(f['due'])}")
        if s.get("gradetype") == "none":
            check(name, "Worth the same", "INFO", f"Not graded in Moodle (type None); Aoroa gives it {f['max']}. Fine if the convenor wanted that.")
        elif s.get("gradetype") == "scale":
            check(name, "Worth the same", "HAND", f"Moodle grades it on the scale \"{s.get('scale')}\"; Aoroa out of {f['max']}. Check the Aoroa grade scheme matches.")
        elif s.get("grade"):
            ok = f["max"] is not None and abs(float(f["max"]) - float(s["grade"])) < 1e-6
            check(name, "Worth the same", "PASS" if ok else "FAIL", f"Moodle {s['grade']}, Aoroa {f['max']}")
        if s.get("availability"):
            check(name, "Release conditions", "HAND", f"Moodle: {restriction(s['availability'], src['groups'])}. Recreate as an Aoroa release condition if still wanted.")

    # ---- everything else: is there an Aoroa topic of the same name? ----
    # A Moodle folder becomes an Aoroa unit or sub-unit, so unit names count as titles too.
    titles = {norm(t["title"]) for t in a["topics"]} | {norm(p) for t in a["topics"] for p in t["path"]}
    NO_EQUIV = {"attendance": "Moodle's attendance register has no Aoroa equivalent here; Aoroa Attendance is set up separately if wanted.",
                "bootstrapelements": "A Moodle layout block; its content, if any, belongs in a page."}
    other = [c for c in src["cms"] if c["module"] not in ("quiz", "assign", "subsection", "label")]
    for c in [c for c in other if c["module"] in NO_EQUIV]:
        check(c["name"], "No Aoroa equivalent", "INFO", NO_EQUIV[c["module"]])
    other = [c for c in other if c["module"] not in NO_EQUIV]
    missing = [c for c in other if norm(c["name"]) not in titles]
    where = {}
    for t in a["topics"]:
        where.setdefault(norm(t["title"]), " › ".join(t["path"]))
        for i, p in enumerate(t["path"]):
            where.setdefault(norm(p), " › ".join(t["path"][:i + 1]))
    for c in other:
        if c not in missing:
            check(c["name"], f"{c['module'].capitalize()} in Aoroa", "PASS", f"In {where.get(norm(c['name']), 'Aoroa')}")
    for c in missing:
        if not c["visible"]:
            check(c["name"], "Not needed in Aoroa", "INFO", f"Hidden from students in Moodle 2026 ({c['module']}), so not carried over.")
        elif c["module"] == "url":
            check(c["name"], "Link in Aoroa", "HAND", "Not in Aoroa. If the wizard removed it as a dead link, fine (Med rule); otherwise add it.")
        elif c["module"] == "lti" and LTI_EQUIV.get(c.get("ltitype"), ("", ""))[0] in titles:
            check(c["name"], "External tool in Aoroa", "PASS", f"Covered by {LTI_EQUIV[c['ltitype']][1]} in Mea Hirahira | Essentials.")
        elif c["module"] == "lti":
            check(c["name"], "External tool in Aoroa", "HAND", "A Moodle external tool (recordings or readings) with no Aoroa link. "
                  "Recordings come through the EchoVideo link and readings through eReserve, both in Mea Hirahira | Essentials: add them there.")
        else:
            check(c["name"], f"{c['module'].capitalize()} in Aoroa", "FAIL", "Nothing with this title in Aoroa.")
    labels = [c for c in src["cms"] if c["module"] == "label"]
    body = norm(a.get("text", ""))
    for c in labels:
        # Share of the label's 4-word runs that appear in Aoroa's pages: robust to Moodle repeating a truncated name first.
        words = norm(re.sub(r"^Select activity", "", c.get("text", ""))).split()
        runs = {" ".join(words[i:i + 4]) for i in range(max(1, len(words) - 3))} if words else set()
        share = sum(r in body for r in runs) / len(runs) if runs else 0
        if len(words) < 12:   # a heading-only label: its name as a unit, topic or phrase is enough
            share = 1.0 if norm(c["name"]) in body or norm(c["name"]) in titles else share
        found = share >= 0.6
        check(f"Label: {c['name'][:50]}", "Text is in an Aoroa page", "PASS" if found else ("HAND" if not body else "FAIL"),
              f"{share:.0%} of its wording found" + ("" if found else ". Check the wizard's Pages tab."))
    leftover = [q for q in a["quizzes"]]
    check("Aoroa quizzes", "None left in Aoroa (Med rule: quizzes stay in MedMoodle)", "PASS" if not leftover else "FAIL",
          "; ".join(q["name"] for q in leftover))

    summary = {s: sum(r["status"] == s for r in rows) for s in ("PASS", "FAIL", "HAND", "INFO")}
    return {"code": code, "moodle_at": m["at"], "aoroa_at": a["at"], "summary": summary, "rows": rows}


def markdown(v):
    L = [f"# {v['code']}: Moodle → Aoroa validation", "",
         f"Moodle read {v['moodle_at'][:16].replace('T', ' ')} UTC, Aoroa read {v['aoroa_at'][:16].replace('T', ' ')} UTC. "
         "Moodle 2026 is the source of truth.", "",
         f"**{v['summary']['PASS']} pass · {v['summary']['FAIL']} fail · {v['summary']['HAND']} need a person · {v['summary']['INFO']} for information**", ""]
    order = {"FAIL": 0, "HAND": 1, "PASS": 2, "INFO": 3}
    for title, keep in (("Fix before sign-off", "FAIL"), ("Needs a person", "HAND")):
        rs = [r for r in v["rows"] if r["status"] == keep]
        if rs:
            L += [f"## {title}", ""] + [f"- [ ] **{r['item']}**: {r['check']}. {r['detail']}" for r in rs] + [""]
    L += ["## Every check", "", "| Item | Check | Result | Detail |", "|---|---|---|---|"]
    for r in sorted(v["rows"], key=lambda r: (r["item"], order[r["status"]])):
        cell = lambda s: html.unescape(s).replace("|", "/")
        L.append(f"| {cell(r['item'])} | {cell(r['check'])} | {r['status']} | {cell(r['detail'])} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    out = DATA / "validation"
    out.mkdir(exist_ok=True)
    for code in sys.argv[1:]:
        v = validate(code)
        (out / f"{code}.json").write_text(json.dumps(v, indent=1, ensure_ascii=False), encoding="utf-8")
        (out / f"{code}.md").write_text(markdown(v), encoding="utf-8")
        print(code, v["summary"])
