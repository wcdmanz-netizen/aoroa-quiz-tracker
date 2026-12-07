#!/usr/bin/env python3
"""Readiness report: last year's MedMoodle course (current state) vs the 2027 Aoroa course and the 2027
MedMoodle quiz host (future state), for every 2027 Med paper.

    python analyse.py                       # reads data/*.json, writes data/report.html + CSVs

Inputs come from collect_moodle.js and collect_aoroa.js (read-only collectors run in a signed-in browser).
Every activity in the 2026 Moodle course gets an expected home and a status:

    carried       found in the 2027 Aoroa course (or, for quizzes, linked from it into MedMoodle)
    partly        a step is done but not the last one (e.g. quiz copied into Moodle 2027 but not linked)
    missing       expected in Aoroa and not found
    decide        Moodle activity type with no settled Aoroa home: someone has to decide
    n/a           structure only, or hidden in Moodle last year (listed, not counted)

Matching is by title (accents, case and punctuation ignored, then close matches), so renamed items can
show as missing: the report is a guide for people, not a verdict.
"""
from __future__ import annotations

import csv, difflib, html, json, re, sys, unicodedata
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
YEAR, PREV = "2027", "2026"

# Moodle activity type -> (group, where it goes in the future state)
KIND = {
    "resource": ("content", "Aoroa content (file)"), "url": ("content", "Aoroa content (link)"),
    "page": ("content", "Aoroa content (page)"), "folder": ("content", "Aoroa content (module/files)"),
    "book": ("content", "Aoroa content (no Book tool: pages)"),
    "label": ("text", "Aoroa content or template text"), "bootstrapelements": ("text", "Aoroa template text / Elements"),
    "quiz": ("quiz", "stays in MedMoodle, linked from Aoroa (LTI)"),
    "assign": ("assign", "Aoroa assignment, or stays in MedMoodle (LTI)"),
    "hvp": ("h5p", "otago.h5p.com, linked from Aoroa (LTI)"), "h5pactivity": ("h5p", "otago.h5p.com, linked from Aoroa (LTI)"),
    "scorm": ("scorm", "Aoroa SCORM"), "forum": ("forum", "Aoroa discussion"), "lti": ("lti", "Aoroa link to the same tool"),
    "subsection": ("structure", "Aoroa sub-module"),
}
# Types with no settled home. Notes follow the Med activities analysis (Moodle_to_Brightspace_activities.docx).
DECIDE = {
    "questionnaire": "Aoroa Surveys", "feedback": "Aoroa Surveys", "choice": "Aoroa Surveys",
    "scheduler": "MedSchool (booking into sessions; O365 Bookings?)", "organizer": "MedSchool (booking into sessions)",
    "attendance": "Seeking solutions (Attendance/Qwickly); critical in years 2-3",
    "data": "MedSchool (database, logbooks)", "glossary": "No solution (Aoroa glossary is course-only)",
    "subcourse": "Grades from another course: Learner Insights?", "checklist": "Aoroa Checklist (check functionality)",
    "groupselect": "Aoroa Groups with self-enrol", "publication": "No equivalent (student folder)",
    "lesson": "Not decided", "zoom": "Aoroa Zoom link", "turnitintooltwo": "Turnitin in Aoroa assignments",
    "workshop": "Self-assessments / FeedbackFruits", "customcert": "Aoroa certificates", "wiki": "Not decided",
}
COUNTED = {"content", "text", "quiz", "assign", "h5p", "scorm", "forum", "lti"}


def norm(s):
    s = unicodedata.normalize("NFKD", html.unescape(s or "")).encode("ascii", "ignore").decode()
    s = re.sub(r"\.(pdf|docx?|pptx?|xlsx?|png|jpe?g|html?)$", "", s.strip().lower())
    return re.sub(r"[^a-z0-9]", "", s)


class Finder:
    """Title lookup over the things in one course."""

    def __init__(self, titles):
        self.exact = {}
        for t in titles:
            n = norm(t)
            if n:
                self.exact.setdefault(n, t)
        self.keys = list(self.exact)

    def find(self, title):
        n = norm(title)
        if not n:
            return None
        if n in self.exact:
            return self.exact[n]
        digits = re.findall(r"\d+", n)
        same_nums = lambda k: re.findall(r"\d+", k) == digits   # "Case 23" is not "Case 20"
        if len(n) >= 10:
            for k in self.keys:
                if len(k) >= 10 and (k.startswith(n[:40]) or n.startswith(k[:40])) and same_nums(k):
                    return self.exact[k]
        m = [k for k in difflib.get_close_matches(n, self.keys, n=3, cutoff=0.86) if same_nums(k)]
        return self.exact[m[0]] if m else None


def load():
    rd = lambda n: json.loads((DATA / n).read_text(encoding="utf-8"))
    jira = {r["paper"]: r for r in rd("jira.json")} if (DATA / "jira.json").exists() else {}
    return rd("moodle_courses.json"), rd("moodle_state.json"), rd("moodle_lti.json"), rd("aoroa_courses.json"), jira


def pick_aoroa(aoroa, code):
    cands = [(k, v) for k, v in aoroa.items() if v["course"].get("code") == code]
    live = [c for c in cands if (c[1]["course"].get("dept") or "") != "Staging"] or cands
    return max(live, key=lambda c: len(c[1]["items"]) if isinstance(c[1]["items"], list) else 0, default=(None, None))


def source_for(code, moodle_by_short):
    """Last year's Moodle course for a 2027 paper: same code with 2026, else the same campus and year with a
    paper name that is a prefix of the other ("2027d4_Surg" <- "2026d4_Surgery"). Never another campus."""
    exact = code.replace(YEAR, PREV, 1)
    if exact in moodle_by_short:
        return moodle_by_short[exact]
    m = re.match(rf"{YEAR}([a-z])(\d)_(.+)$", code)
    if m:
        hits = []
        for s, c in moodle_by_short.items():
            mm = re.match(rf"{PREV}([a-z])(\d)_(.+)$", s)
            if mm and mm.group(1) == m.group(1) and mm.group(2) == m.group(2):
                a, b = mm.group(3).lower(), m.group(3).lower()
                if a.startswith(b) or b.startswith(a):
                    hits.append(c)
        if len(hits) == 1:
            return hits[0]
    return None


TODAY = "2026-12-07"
DONE = {"Closed", "Awaiting Academic Sign-off", "Awaiting IDL Approval", "Implementing Recommendations"}
EARLY = {"Open", "To Do", "Educator Contacted", "Educator Ready", "Ready for Initial Consultation"}


def board_flags(j, state, done, total, q_linked, q_total, starts):
    """Where the Jira ticket and what is actually in Aoroa/MedMoodle disagree, or time is short."""
    f, st = [], j.get("status", "")
    if not j:
        f.append("no ticket")
    if st in DONE and (state in ("not started", "no Aoroa course") or (total and done / total < 0.6)):
        f.append(f"ticket says {st}, but only {done}/{total} activities found")
    if st in DONE and q_total and q_linked < q_total:
        f.append(f"ticket says {st}, but {q_total - q_linked} of {q_total} quizzes not linked")
    if st in EARLY and state == "content in place":
        f.append("content looks in place: ticket may be behind")
    if j.get("due") and j["due"] < TODAY and st not in ("Closed",):
        f.append(f"ticket due {j['due']} (overdue)")
    if starts and j.get("due") and j["due"] > starts:
        f.append(f"ticket due {j['due']}, after teaching starts {starts}")
    if st == "On Hold" and starts and starts < "2027-03":
        f.append(f"on hold, starts {starts}")
    return f


def analyse():
    mcourses, mstate, mlti, aoroa, jira = load()
    by_short = {c["shortname"]: c for c in mcourses}
    codes = sorted({c["shortname"] for c in mcourses if c["shortname"].startswith(YEAR)}
                   | {v["course"]["code"] for v in aoroa.values() if str(v["course"].get("code", "")).startswith(YEAR)})
    papers, rows = [], []
    for code in codes:
        aid, a = pick_aoroa(aoroa, code)
        m27 = by_short.get(code)
        src = source_for(code, by_short)
        items = a["items"] if a and isinstance(a.get("items"), list) else []
        content = [i for i in items if i["k"] != "M"]
        st27 = mstate.get(str(m27["id"]), {}) if m27 else {}
        st26 = mstate.get(str(src["id"]), {}) if src else {}
        published = set(map(norm, mlti.get(str(m27["id"]), []))) if m27 else set()

        f_content = Finder([i["t"] for i in content] + [i["f"] for i in content if i.get("f")] + [i["t"] for i in items if i["k"] == "M"])
        f_quiz = Finder([q["n"] for q in (a or {}).get("quizzes", []) if isinstance(q, dict)])
        f_drop = Finder([d["n"] for d in (a or {}).get("dropbox", []) if isinstance(d, dict)])
        f_forum = Finder([f for f in (a or {}).get("forums", []) if isinstance(f, str)])
        lti = (a or {}).get("lti", []) if a else []
        f_mlink = Finder([l["n"] for l in lti if "medschool" in (l["host"] or "")] + [l["n"].split(":", 1)[-1].strip() for l in lti if "medschool" in (l["host"] or "")])
        f_h5p = Finder([l["n"] for l in lti if "h5p" in (l["host"] or "")])
        f_anylti = Finder([l["n"] for l in lti] + [i["t"] for i in content if i.get("u") == "lti"])
        f_m27 = Finder([c["name"] for c in st27.get("cms", [])])

        cnt = Counter()
        for cm in st26.get("cms", []):
            mod, name, vis = cm["mod"], html.unescape(cm["name"]), cm["vis"]
            group, dest = KIND.get(mod, ("decide", DECIDE.get(mod, "Not decided")))
            found, status = None, "missing"
            if group == "structure":
                status = "n/a"
            elif group == "decide":
                status = "decide"
            elif group == "quiz":
                found = f_mlink.find(name)
                if found:
                    status = "carried"
                elif norm(name) in published or f_m27.find(name):
                    status, found = "partly", ("published in Moodle 2027, not linked" if norm(name) in published
                                               else "in Moodle 2027, not published or linked")
                elif f_quiz.find(name):
                    status, found = "partly", "only an Aoroa quiz copy (" + f_quiz.find(name) + ")"
            elif group == "assign":
                found = f_drop.find(name) or f_mlink.find(name)
                status = "carried" if found else ("partly" if f_m27.find(name) else "missing")
            elif group == "h5p":
                found = f_h5p.find(name) or f_anylti.find(name) or f_content.find(name)
                status = "carried" if found else "missing"
            elif group == "forum":
                if norm(name) in ("announcements", "newsforum", "news"):
                    status, found = "n/a", "Aoroa Announcements"
                else:
                    found = f_forum.find(name) or f_content.find(name)
                    status = "carried" if found else "missing"
            elif group == "lti":
                found = f_anylti.find(name) or f_content.find(name)
                status = "carried" if found else "missing"
            else:  # content, text, scorm
                found = f_content.find(name)
                status = "carried" if found else ("dropped?" if group == "text" else "missing")
            if not vis and status not in ("n/a",):
                status = "n/a (hidden in " + PREV + ")" if status != "carried" else status
            cnt[(group, status)] += 1
            rows.append({"paper": code, "moodle_type": mod, "group": group, "activity": name, "visible_2026": vis,
                         "future_home": dest, "status": status, "found_as": found or ""})

        counted = {k: v for k, v in cnt.items() if k[0] in COUNTED and not k[1].startswith("n/a") and k[1] != "dropped?"}
        total = sum(counted.values())
        done = sum(v for k, v in counted.items() if k[1] == "carried")
        q_total = sum(v for (g, s), v in counted.items() if g == "quiz")
        q_linked = cnt[("quiz", "carried")]
        decide = cnt[("decide", "decide")]
        decide_types = Counter(r["moodle_type"] for r in rows if r["paper"] == code and r["status"] == "decide")
        if not a:
            state = "no Aoroa course"
        elif not content:
            state = "not started"
        elif total and done / total >= 0.8 and q_linked == q_total:
            state = "content in place"
        else:
            state = "in progress"
        j = jira.get(code, {})
        flags = board_flags(j, state, done, total, q_linked, q_total, ((a or {}).get("course", {}).get("start") or "")[:10])
        papers.append({
            "jira": j.get("key", ""), "jira_status": j.get("status", ""), "jira_due": j.get("due", ""), "check": "; ".join(flags),
            "paper": code, "name": (a or {}).get("course", {}).get("name") or (m27 or {}).get("fullname", ""),
            "aoroa_id": aid or "", "starts": ((a or {}).get("course", {}).get("start") or "")[:10],
            "dept": (a or {}).get("course", {}).get("dept", ""), "state": state,
            "source_2026": src["shortname"] if src else "", "source_activities": len(st26.get("cms", [])),
            "to_move": total, "carried": done, "pct": round(100 * done / total) if total else None,
            "quizzes": q_total, "quizzes_linked": q_linked,
            "quizzes_partly": cnt[("quiz", "partly")], "assignments": sum(v for (g, s), v in counted.items() if g == "assign"),
            "h5p": sum(v for (g, s), v in counted.items() if g == "h5p"), "decide": decide,
            "decide_types": ", ".join(f"{k} {v}" for k, v in decide_types.most_common()),
            "aoroa_items": len(content), "aoroa_moodle_links": sum(1 for l in lti if "medschool" in (l["host"] or "")),
            "moodle_2027_activities": len(st27.get("cms", [])), "moodle_2027_published": len(published),
            "aoroa_grading": (a or {}).get("gradeSystem") or "", "aoroa_grade_items": len((a or {}).get("grades") or []),
        })
    return papers, rows


def write(papers, rows):
    for name, data in (("papers.csv", papers), ("activities.csv", rows)):
        with open(DATA / name, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader(); w.writerows(data)
    (DATA / "report.html").write_text(render(papers, rows), encoding="utf-8")


def render(papers, rows):
    e = lambda s: html.escape(str(s if s is not None else ""))
    states = Counter(p["state"] for p in papers)
    tot = lambda k: sum(p[k] or 0 for p in papers)
    by_paper = defaultdict(list)
    for r in rows:
        by_paper[r["paper"]].append(r)
    decide_all = Counter(r["moodle_type"] for r in rows if r["status"] == "decide")
    flagged = sum(1 for p in papers if p["check"] and p["check"] != "no ticket")
    states["board needs a check"] = flagged
    cards = "".join(f'<div class=card><b>{v}</b><span>{e(k)}</span></div>' for k, v in
                    [("papers", len(papers))] + sorted(states.items(), key=lambda x: -x[1]))
    totals = (f"<p>Across all papers: <b>{tot('to_move'):,}</b> activities to move, <b>{tot('carried'):,}</b> found in Aoroa. "
              f"<b>{tot('quizzes'):,}</b> quizzes, <b>{tot('quizzes_linked'):,}</b> already linked from Aoroa to MedMoodle. "
              f"<b>{tot('decide'):,}</b> activities of types that need a decision: "
              + ", ".join(f"{e(k)} {v}" for k, v in decide_all.most_common()) + ".</p>")
    cols = [("paper", "Paper"), ("jira", "Ticket"), ("jira_status", "Board status"), ("state", "Measured state"), ("starts", "Starts"), ("source_2026", "Source (Moodle 2026)"),
            ("to_move", "To move"), ("pct", "% found"), ("quizzes", "Quizzes"), ("quizzes_linked", "Linked"),
            ("assignments", "Assign."), ("h5p", "H5P"), ("decide", "Decide"), ("aoroa_items", "Aoroa items"),
            ("moodle_2027_activities", "Moodle 2027 acts"), ("check", "Check")]
    head = "".join(f'<th onclick="sortBy({i})">{e(t)}</th>' for i, (_, t) in enumerate(cols))
    body = []
    for p in papers:
        cls = p["state"].replace(" ", "-")
        cell = lambda k: (f'<a href="https://otagouni.atlassian.net/browse/{e(p[k])}">{e(p[k])}</a>' if k == "jira" and p[k]
                          else f'{e(p[k])}{"%" if k == "pct" and p[k] is not None else ""}')
        cells = "".join(f'<td>{cell(k)}</td>' for k, _ in cols)
        det = by_paper.get(p["paper"], [])
        need = [r for r in det if r["status"] not in ("carried", "n/a") and not r["status"].startswith("n/a")]
        sub = "".join(f'<tr class="s-{e(r["status"].split()[0])}"><td>{e(r["moodle_type"])}</td><td>{e(r["activity"])}</td>'
                      f'<td>{e(r["status"])}</td><td>{e(r["found_as"] or r["future_home"])}</td></tr>' for r in need)
        extra = (f'<tr class=detail><td colspan={len(cols)}><details><summary>{len(need)} to look at '
                 f'({len(det)} activities in {e(p["source_2026"] or "no source")}){" · decide: " + e(p["decide_types"]) if p["decide_types"] else ""}</summary>'
                 f'<table class=sub><tr><th>Type</th><th>Activity (Moodle {PREV})</th><th>Status</th><th>Found as / future home</th></tr>{sub}</table>'
                 f'</details></td></tr>') if det else ""
        body.append(f'<tr class="p {cls}">{cells}</tr>{extra}')
    return f"""<!doctype html><html lang=en-NZ><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>2027 Med papers: Moodle to Aoroa readiness</title><style>
:root{{color-scheme:light dark;--ink:#1d2430;--muted:#5b6472;--line:#d9dee6;--bg:#fff;--card:#f6f8fb}}
@media (prefers-color-scheme:dark){{:root{{--ink:#e8ecf2;--muted:#a3adbb;--line:#2f3744;--bg:#12161d;--card:#1a2029}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{padding:20px}} h1{{font-size:1.4rem;margin:0 0 4px}} .muted{{color:var(--muted)}}
.cards{{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}} .card{{background:var(--card);border-radius:8px;padding:10px 14px;min-width:110px}}
.card b{{display:block;font-size:1.5rem}} .card span{{color:var(--muted)}}
table{{border-collapse:collapse;width:100%}} th,td{{text-align:left;padding:5px 7px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{cursor:pointer;color:var(--muted);position:sticky;top:0;background:var(--bg)}} .sub th{{position:static;cursor:default}}
.wrap{{overflow-x:auto}} tr.detail td{{border-bottom:2px solid var(--line);padding-top:0}} summary{{cursor:pointer;color:var(--muted)}}
tr.not-started td:nth-child(4){{color:#c0392b;font-weight:600}} tr.content-in-place td:nth-child(4){{color:#1e8449;font-weight:600}}
tr.in-progress td:nth-child(4){{color:#b9770e;font-weight:600}} .s-missing td:nth-child(3){{color:#c0392b}} .s-decide td:nth-child(3){{color:#7d3c98}}
.s-partly td:nth-child(3){{color:#b9770e}} input{{padding:6px 8px;width:260px;margin:6px 0}}
</style><main>
<h1>2027 Med papers: Moodle to Aoroa readiness</h1>
<p class=muted>Current state: each paper's {PREV} MedMoodle course. Future state: the {YEAR} Aoroa course, with quizzes staying in
MedMoodle and linked from Aoroa. Read-only snapshot. Matching is by title, so renamed items can show as missing.</p>
<div class=cards>{cards}</div>{totals}
<input id=q placeholder="Filter papers (e.g. d3, OPH, not started)" oninput="filt(this.value)">
<div class=wrap><table id=t><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>
<p class=muted>States: <b>not started</b> = empty Aoroa course; <b>in progress</b> = some content; <b>content in place</b> = at least 80% of last
year's activities found and every quiz linked. Statuses: carried, partly (a step left), missing, decide (no settled Aoroa home),
dropped? (text/label blocks not found, often absorbed into pages). Hidden activities from {PREV} are not counted.</p>
</main><script>
function pairs(){{const r=[...document.querySelectorAll('#t tbody tr.p')];return r.map(x=>[x,x.nextElementSibling&&x.nextElementSibling.classList.contains('detail')?x.nextElementSibling:null])}}
function filt(v){{v=v.toLowerCase();pairs().forEach(([a,b])=>{{const s=a.innerText.toLowerCase().includes(v);a.style.display=s?'':'none';if(b)b.style.display=s?'':'none'}})}}
let dir=1;function sortBy(i){{dir=-dir;const tb=document.querySelector('#t tbody');const p=pairs();const val=x=>{{const t=x.cells[i].innerText.replace('%','');return isNaN(+t)||t===''?t:+t}};
p.sort((a,b)=>{{const x=val(a[0]),y=val(b[0]);return (x>y?1:x<y?-1:0)*dir}});p.forEach(([a,b])=>{{tb.appendChild(a);if(b)tb.appendChild(b)}})}}
</script></html>"""


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    papers, rows = analyse()
    write(papers, rows)
    print(json.dumps({"papers": len(papers), "activities": len(rows), "states": Counter(p["state"] for p in papers)}, default=str))
