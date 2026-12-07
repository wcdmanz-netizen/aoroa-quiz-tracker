#!/usr/bin/env python3
"""Burndown and automation report for the Med migration.

    python burndown.py        # reads data/*.json, writes data/burndown.html, data/automation.csv
                              # and today's snapshot in data/snapshots/

Three views:

1. Ticket burndown, from the Jira status history (data/jira_history.json): how many paper tickets
   were in each workflow stage each week, against a "planned" line drawn from the tickets' due dates.
2. Work remaining, from today's snapshot (analyse.py): missing activities, unlinked quizzes and open
   decisions, grouped by when each paper starts teaching.
3. Automation opportunities: what a script could do or list instead of a person, with counts.

Each run saves a snapshot of per-paper counts, so later runs can draw a real content burndown
(Aoroa's own modified dates are copied from the source course, so they can't give history).
Effort figures use the ASSUMPTIONS below: they are guesses to edit, not measurements.
"""
from __future__ import annotations

import csv, datetime as dt, html, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

import analyse as A

DATA = A.DATA
SNAP = DATA / "snapshots"
TODAY = dt.date.fromisoformat(A.TODAY)
TEACHING = dt.date(2027, 1, 25)
JIRA_URL = "https://otagouni.atlassian.net/browse/"

# Workflow order, read from the transitions on the board.
STAGES = ["Not started", "Initial uplift", "With educator", "Implementing", "Awaiting approval", "Closed"]
STAGE_OF = {"Open": 0, "To Do": 0, "Initial Uplift in Progress": 1, "Educator Contacted": 2, "Educator Ready": 2,
            "Ready for Initial Consultation": 2, "Implementing Recommendations": 3, "Work in progress": 3,
            "Awaiting IDL Approval": 4, "Awaiting Academic Sign-off": 4, "Closed": 5}
HOLD = "On Hold"

# Minutes per unit of work. Guesses: change them to match what the team sees.
ASSUMPTIONS = {
    "content item copied by hand": 4, "content item copied by script (checking only)": 1,
    "quiz published and linked by hand": 15, "quiz linked by script (checking only)": 3,
    "H5P moved to otago.h5p.com and linked": 20, "assignment set up": 20,
    "decision for one activity type (made once, for all papers)": 120, "applying a decision to one activity": 10,
}


def stage_on(t, day):
    """A ticket's status on a day, replayed from its status changes."""
    if day < dt.date.fromisoformat(t["created"]):
        return None
    tr = t["transitions"]
    status = tr[0][1] if tr else t["status"]
    for d, _, to in tr:
        if dt.date.fromisoformat(d[:10]) <= day:
            status = to
    return status


def weeks(start, end):
    d = start
    while d <= end:
        yield d
        d += dt.timedelta(days=7)
    if d - dt.timedelta(days=7) != end:
        yield end


def ticket_burndown(tickets):
    start = min(dt.date.fromisoformat(t["created"]) for t in tickets)
    start -= dt.timedelta(days=start.weekday())  # Monday
    series = []
    for day in weeks(start, TODAY):
        c = Counter()
        for t in tickets:
            s = stage_on(t, day)
            if s is None:
                continue
            c[HOLD if s == HOLD else STAGES[STAGE_OF.get(s, 0)]] += 1
        if c:
            series.append((day, c))
    # Throughput: tickets closed, and tickets reaching approval or later, per week since the first close.
    first = {}
    for t in tickets:
        for d, _, to in t["transitions"]:
            if STAGE_OF.get(to, -1) >= 4 and t["key"] not in first:
                first[t["key"]] = dt.date.fromisoformat(d[:10])
    closed = sorted(dt.date.fromisoformat(d[:10]) for t in tickets for d, _, to in t["transitions"] if to == "Closed")
    span = max((TODAY - closed[0]).days / 7, 1) if closed else 1
    approval_span = max((TODAY - min(first.values())).days / 7, 1) if first else 1
    return series, {"closed": len(closed), "close_rate": len(closed) / span, "first_close": closed[0] if closed else None,
                    "reached_approval": len(first), "approval_rate": len(first) / approval_span}


def planned(tickets, days):
    """Tickets still open on each day if every ticket closed on its current due date."""
    out = []
    for day in days:
        out.append(sum(1 for t in tickets if dt.date.fromisoformat(t["created"]) <= day
                       and (not t["due"] or dt.date.fromisoformat(t["due"]) > day)))
    return out


def cohort(starts):
    if not starts:
        return "Start date not set"
    d = dt.date.fromisoformat(starts)
    if d < dt.date(2027, 2, 1):
        return "Starts January"
    if d < dt.date(2027, 3, 1):
        return "Starts February"
    if d < dt.date(2027, 5, 1):
        return "Starts March-April"
    return "Starts May or later"


COHORTS = ["Starts January", "Starts February", "Starts March-April", "Starts May or later", "Start date not set"]


def remaining(papers, rows):
    by_paper = {p["paper"]: p for p in papers}
    out = defaultdict(Counter)
    for r in rows:
        p = by_paper[r["paper"]]
        c = out[cohort(p["starts"])]
        g, s = r["group"], r["status"]
        if s.startswith("n/a") or s in ("carried", "dropped?"):
            continue
        if g == "quiz":
            c["quizzes to link"] += 1
        elif g == "h5p":
            c["H5P to move"] += 1
        elif g == "assign":
            c["assignments to set up"] += 1
        elif g == "decide":
            c["activities waiting on a decision"] += 1
        elif s == "missing":
            c["content items missing"] += 1
    for p in papers:
        c = out[cohort(p["starts"])]
        c["papers"] += 1
        c["papers not started"] += p["state"] in ("not started", "no Aoroa course")
        c["papers with content in place"] += p["state"] == "content in place"
    return out


def automation(papers, rows, aoroa):
    """What a script could do or list. Returns (summary counts, detail rows for automation.csv)."""
    by_paper = {p["paper"]: p for p in papers}
    staging = {}
    for v in aoroa.values():
        if (v["course"].get("dept") or "") == "Staging" and isinstance(v.get("items"), list):
            code = v["course"].get("code")
            if code not in staging or len(v["items"]) > len(staging[code]["items"]):
                staging[code] = v
    finders = {}

    def in_staging(paper, name):
        src = by_paper[paper]["source_2026"]
        if src not in staging:
            return None
        if src not in finders:
            it = staging[src]["items"]
            finders[src] = A.Finder([i["t"] for i in it] + [i.get("f") or "" for i in it if i["k"] != "M"])
        return finders[src].find(name)

    s, detail = Counter(), []
    add = lambda paper, action, item, note="": detail.append(
        {"paper": paper, "jira": by_paper.get(paper, {}).get("jira", ""), "action": action, "item": item, "detail": note})
    for r in rows:
        g, st, paper = r["group"], r["status"], r["paper"]
        if st.startswith("n/a") or st in ("carried", "dropped?"):
            continue
        if g == "quiz":
            fa = r["found_as"]
            if fa.startswith("published"):
                s["quiz: published in Moodle 2027, not linked"] += 1
                add(paper, "create the LTI link in Aoroa (script)", r["activity"])
            elif fa.startswith("in Moodle 2027"):
                s["quiz: in Moodle 2027, not published"] += 1
                add(paper, "publish as LTI tool in Moodle, then link (script)", r["activity"])
            elif fa.startswith("only an Aoroa"):
                s["quiz: only an Aoroa copy (hidden)"] += 1
                add(paper, "copy quiz to Moodle 2027, publish, link; retire the Aoroa copy", r["activity"], fa)
            else:
                s["quiz: not in Moodle 2027 yet"] += 1
                add(paper, "copy quiz from Moodle 2026 to 2027 (backup/restore), publish, link", r["activity"])
        elif g in ("content", "text", "forum", "scorm", "lti") and st == "missing":
            hit = in_staging(paper, r["activity"])
            if hit:
                s["missing item found in the paper's Aoroa staging copy"] += 1
                add(paper, "copy from the staging course (script)", r["activity"], "staging: " + hit)
            else:
                s["missing item not in a staging copy"] += 1
                add(paper, "import or build by hand", r["activity"], r["moodle_type"])
        elif g == "decide":
            s["activities waiting on a decision"] += 1
    s["activity types needing a decision"] = len({r["moodle_type"] for r in rows if r["status"] == "decide"})

    # Leftovers and checks in the live 2027 Aoroa courses.
    for p in papers:
        aid = p["aoroa_id"]
        if not aid:
            continue
        a = aoroa[str(aid)]
        items = a["items"] if isinstance(a.get("items"), list) else []
        tops = " ".join(i["t"] for i in items if i["k"] == "M" and i["p"] == "")
        for i in items:
            if i["k"] == "M":
                continue
            f, t = i.get("f") or "", i["t"]
            if re.match(r"(label|page)_\d+\.html?$", f, re.I):
                s["Moodle label/page leftovers (label_123.html)"] += 1
                add(p["paper"], "merge or remove Moodle leftover", t, f)
            if re.search(r"~\d", f):
                s["8.3 short file names (ABCDEF~1.PDF)"] += 1
                add(p["paper"], "rename file", t, f)
            if re.search(r"\b20(2[0-6]|1\d)\b", t):
                s["titles naming an old year (2026 or earlier)"] += 1
                add(p["paper"], "check title year (bulk rename after review)", t)
            if (i.get("u") or "") == "ext:medschool.otago.ac.nz":
                s["direct links to MedMoodle (not LTI)"] += 1
                add(p["paper"], "replace direct MedMoodle link with an LTI link", t)
        if items and "Mea Hirahira" not in tops:
            s["courses without the Med template sections"] += 1
            add(p["paper"], "apply Med template sections", "", "no 'Mea Hirahira | Essentials'")
        elif items and "Aromatawai" not in tops:
            s["courses without the Assessments section"] += 1
            add(p["paper"], "add 'Aromatawai | Assessments' section", "")
        if items and p["aoroa_grading"] == "Points" and p["quizzes"]:
            s["courses with quizzes still on default Points grading"] += 1
            add(p["paper"], "set grade scheme / formula (2027 schemes)", "", f"{p['quizzes']} quizzes")
    return s, detail


def save_snapshot(papers):
    SNAP.mkdir(exist_ok=True)
    snap = {p["paper"]: {k: p[k] for k in ("to_move", "carried", "quizzes", "quizzes_linked", "decide", "state", "jira_status")}
            for p in papers}
    (SNAP / f"{TODAY.isoformat()}.json").write_text(json.dumps(snap), encoding="utf-8")
    hist = []
    for f in sorted(SNAP.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        hist.append((f.stem, sum(v["to_move"] - v["carried"] for v in d.values()),
                     sum(v["quizzes"] - v["quizzes_linked"] for v in d.values())))
    return hist


# ---------- rendering ----------

CSS = """
.viz-root{color-scheme:light;--surface-1:#fff;--text-primary:#191919;--text-secondary:#666;--grid:#e6e6e6;
 --s1:#257de0;--s2:#f47230;--hold:#9a9a9a;--r250:#84b9f3;--r350:#519ced;--r450:#257de0;--r550:#1b64be;--r650:#0f4a96;--r700:#0e3d7e;--r150:#b6d5f8}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
 --text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--s1:#338ced;--s2:#e76624;--hold:#777;
 --r150:#cce3fd;--r250:#9dc8f7;--r350:#6aabf1;--r450:#338ced;--r550:#2370cd;--r650:#1757ac;--r700:#1757ac}}
body{margin:0;background:var(--surface-1)}
.viz-root{font:14px/1.45 system-ui,sans-serif;color:var(--text-primary);background:var(--surface-1);max-width:1100px;margin:auto;padding:24px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 6px}p.sub,.note{color:var(--text-secondary)}
.tiles{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}.tile{border:1px solid var(--grid);border-radius:8px;padding:10px 14px;min-width:150px}
.tile b{display:block;font-size:26px}.tile span{color:var(--text-secondary);font-size:13px}
table{border-collapse:collapse;width:100%;margin:8px 0}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
svg text{fill:var(--text-secondary);font-size:12px}svg .lab{fill:var(--text-primary)}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:13px;color:var(--text-secondary)}.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.legend i.line{height:2px;border-radius:0;vertical-align:3px}.legend i.dash{height:0;border-top:2px dashed var(--s1);background:none;vertical-align:3px}
details{margin:8px 0}
"""


def e(s):
    return html.escape(str(s if s is not None else ""))


def line_chart(series, plan, plan_days, proj, W=1040, H=300):
    """Tickets not closed (actual), planned by due dates, and the projection at the current close rate."""
    x0, x1 = series[0][0], max(plan_days[-1], TEACHING + dt.timedelta(days=14))
    L, R, T, B = 44, 16, 16, 34
    ymax = max(max(plan), max(sum(c.values()) for _, c in series)) or 1
    ymax = (ymax // 25 + 1) * 25
    X = lambda d: L + (d - x0).days / max((x1 - x0).days, 1) * (W - L - R)
    Y = lambda v: T + (1 - v / ymax) * (H - T - B)
    g = []
    for v in range(0, ymax + 1, 25):
        g.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--grid)"/><text x="{L-6}" y="{Y(v)+4:.1f}" text-anchor="end">{v}</text>')
    d = x0
    while d <= x1:
        if d.day <= 7:
            g.append(f'<text x="{X(d):.1f}" y="{H-12}" text-anchor="middle">{d:%b %Y}</text>')
        d += dt.timedelta(days=7)
    for when, label in ((TODAY, "today"), (TEACHING, "teaching starts 25 Jan")):
        g.append(f'<line x1="{X(when):.1f}" x2="{X(when):.1f}" y1="{T}" y2="{H-B}" stroke="var(--text-secondary)" stroke-dasharray="2 3"/>'
                 f'<text class="lab" x="{X(when)+4:.1f}" y="{T+12}">{label}</text>')
    act = [(day, sum(v for k, v in c.items() if k != "Closed")) for day, c in series]
    pts = lambda P: " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in P)
    g.append(f'<polyline fill="none" stroke="var(--s2)" stroke-width="2" points="{pts(list(zip(plan_days, plan)))}"/>')
    g.append(f'<polyline fill="none" stroke="var(--s1)" stroke-width="2" points="{pts(act)}"/>')
    g.append(f'<polyline fill="none" stroke="var(--s1)" stroke-width="2" stroke-dasharray="6 5" points="{pts(proj)}"/>')
    for day, v in act:
        g.append(f'<circle cx="{X(day):.1f}" cy="{Y(v):.1f}" r="4" fill="var(--s1)" stroke="var(--surface-1)" stroke-width="2">'
                 f'<title>{day:%d %b}: {v} tickets not closed</title></circle><circle cx="{X(day):.1f}" cy="{Y(v):.1f}" r="12" fill="transparent"><title>{day:%d %b}: {v} tickets not closed</title></circle>')
    for day, v in zip(plan_days, plan):
        g.append(f'<circle cx="{X(day):.1f}" cy="{Y(v):.1f}" r="10" fill="transparent"><title>{day:%d %b}: {v} would be open if every ticket closed on its due date</title></circle>')
    lastd, lastv = act[-1]
    g.append(f'<text class="lab" x="{X(lastd)+8:.1f}" y="{Y(lastv)+20:.1f}">{lastv} open today</text>')
    pv = proj[-1]
    g.append(f'<text class="lab" x="{X(pv[0])-4:.1f}" y="{Y(pv[1])+20:.1f}" text-anchor="end">{pv[1]:.0f} still open in mid-Feb at this rate</text>')
    return f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Ticket burndown">{"".join(g)}</svg>'


STAGE_COLORS = ["var(--r150)", "var(--r250)", "var(--r350)", "var(--r450)", "var(--r550)", "var(--r700)"]


def stage_bars(series, W=1040, H=260):
    L, R, T, B = 44, 16, 10, 30
    keys = STAGES + [HOLD]
    cols = STAGE_COLORS + ["var(--hold)"]
    ymax = max(sum(c.values()) for _, c in series)
    ymax = (ymax // 25 + 1) * 25
    n = len(series)
    bw = (W - L - R) / n
    Y = lambda v: (v / ymax) * (H - T - B)
    g = []
    for v in range(0, ymax + 1, 25):
        y = H - B - Y(v)
        g.append(f'<line x1="{L}" x2="{W-R}" y1="{y:.1f}" y2="{y:.1f}" stroke="var(--grid)"/><text x="{L-6}" y="{y+4:.1f}" text-anchor="end">{v}</text>')
    for i, (day, c) in enumerate(series):
        x, base = L + i * bw + 3, H - B
        tip = f"{day:%d %b}: " + ", ".join(f"{k} {c[k]}" for k in keys if c[k])
        for k, col in zip(keys, cols):
            h = Y(c[k])
            if h <= 0:
                continue
            g.append(f'<rect x="{x:.1f}" y="{base-h+1:.1f}" width="{bw-6:.1f}" height="{max(h-2,1):.1f}" rx="2" fill="{col}"><title>{e(tip)}</title></rect>')
            base -= h
        g.append(f'<text x="{x+(bw-6)/2:.1f}" y="{H-12}" text-anchor="middle">{day:%d %b}</text>')
    legend = "".join(f'<span><i style="background:{c}"></i>{k}</span>' for k, c in zip(keys, cols))
    return f'<div class="legend">{legend}</div><svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Tickets by stage each week">{"".join(g)}</svg>'


def render(tickets, series, rates, plan_days, plan, proj, rem, auto, papers, hist, detail):
    now = series[-1][1]
    open_now = sum(v for k, v in now.items() if k != "Closed")
    weeks_left = (TEACHING - TODAY).days / 7
    close_by_teaching = rates["close_rate"] * weeks_left
    need_rate = open_now / weeks_left
    h = [f"<!doctype html><html lang=en><meta charset=utf-8><title>Med migration burndown {TODAY}</title>",
         f"<style>{CSS}</style><body><div class=viz-root>",
         f"<h1>Med migration: work remaining</h1><p class=sub>Snapshot {TODAY:%d %b %Y} from Jira (LMSUP, label MedMoodle), "
         f"the 2027 Aoroa courses and MedMoodle. Teaching starts {TEACHING:%d %b %Y}, {weeks_left:.1f} weeks away.</p>",
         '<div class=tiles>',
         f'<div class=tile><b>{open_now}</b><span>of {len(tickets)} paper tickets not closed</span></div>',
         f'<div class=tile><b>{rates["close_rate"]:.1f}/wk</b><span>closed per week since {rates["first_close"]:%d %b}</span></div>',
         f'<div class=tile><b>{need_rate:.0f}/wk</b><span>needed to close the rest by 25 Jan</span></div>',
         f'<div class=tile><b>{close_by_teaching:.0f}</b><span>more closed by 25 Jan at the current rate</span></div>',
         f'<div class=tile><b>{now[HOLD]}</b><span>on hold</span></div></div>',
         "<h2>Ticket burndown</h2>",
         '<div class=legend><span><i class=line style="background:var(--s1)"></i>Tickets not closed</span>'
         '<span><i class=dash></i>Projection at the current close rate</span>'
         '<span><i class=line style="background:var(--s2)"></i>Planned: open if each ticket closed on its due date</span></div>',
         line_chart(series, plan, plan_days, proj),
         "<p class=note>The planned line uses today's due dates: dates moved since then are not shown. "
         f"{rates['reached_approval']} tickets have reached approval or later ({rates['approval_rate']:.1f} a week); "
         "approval lag counts as well as build work.</p>",
         "<h2>Where the tickets are each week</h2>", stage_bars(series),
         "<details><summary>Table</summary><table><tr><th>Week of</th>" + "".join(f"<th class=n>{k}</th>" for k in STAGES + [HOLD]) + "</tr>"
         + "".join(f"<tr><td>{d:%d %b}</td>" + "".join(f"<td class=n>{c[k]}</td>" for k in STAGES + [HOLD]) + "</tr>" for d, c in series)
         + "</table></details>"]

    # Ticket stage by start-date cohort: the January papers are what matters for 25 Jan.
    start_of = {p["jira"]: p["starts"] for p in papers if p["jira"]}
    cs = defaultdict(Counter)
    for t in tickets:
        st = t["status"]
        cs[cohort(start_of.get(t["key"], ""))][HOLD if st == HOLD else STAGES[STAGE_OF.get(st, 0)]] += 1
    cohorts = [c for c in COHORTS if cs[c]]
    h.append("<h2>Ticket stage today, by when the paper starts</h2><table><tr><th></th>" + "".join(f"<th class=n>{k}</th>" for k in STAGES + [HOLD])
             + "<th class=n>Tickets</th></tr>" + "".join(
                 f"<tr><td>{c}</td>" + "".join(f"<td class=n>{cs[c][k]}</td>" for k in STAGES + [HOLD]) + f"<td class=n><b>{sum(cs[c].values())}</b></td></tr>"
                 for c in cohorts) + "</table><p class=note>Tickets matched to papers by key; tickets for resource courses have no start date.</p>")

    # Remaining work by cohort
    keys = ["papers", "papers not started", "papers with content in place", "content items missing", "quizzes to link",
            "H5P to move", "assignments to set up", "activities waiting on a decision"]
    h.append("<h2>Work remaining, by when the paper starts</h2><table><tr><th></th>"
             + "".join(f"<th class=n>{c}</th>" for c in COHORTS if rem[c]) + "<th class=n>Total</th></tr>")
    for k in keys:
        h.append(f"<tr><td>{k}</td>" + "".join(f"<td class=n>{rem[c][k]:,}</td>" for c in COHORTS if rem[c])
                 + f"<td class=n><b>{sum(rem[c][k] for c in COHORTS):,}</b></td></tr>")
    A0 = ASSUMPTIONS
    hrs = lambda r: (r["content items missing"] * A0["content item copied by hand"] + r["quizzes to link"] * A0["quiz published and linked by hand"]
                     + r["H5P to move"] * A0["H5P moved to otago.h5p.com and linked"] + r["assignments to set up"] * A0["assignment set up"]
                     + r["activities waiting on a decision"] * A0["applying a decision to one activity"]) / 60
    h.append("<tr><td>hours by hand (guessed unit times; type-level decisions not included)</td>" + "".join(
        f"<td class=n>{hrs(rem[c]):,.0f}</td>" for c in COHORTS if rem[c]) + f"<td class=n><b>{sum(hrs(rem[c]) for c in COHORTS):,.0f}</b></td></tr>")
    h.append("</table>")
    # Effort under the assumptions
    tot = Counter()
    for c in COHORTS:
        tot.update(rem[c])
    A_ = ASSUMPTIONS
    staged = auto["missing item found in the paper's Aoroa staging copy"]
    q_script = auto["quiz: published in Moodle 2027, not linked"] + auto["quiz: in Moodle 2027, not published"]
    manual = (tot["content items missing"] * A_["content item copied by hand"] + tot["quizzes to link"] * A_["quiz published and linked by hand"]
              + tot["H5P to move"] * A_["H5P moved to otago.h5p.com and linked"] + tot["assignments to set up"] * A_["assignment set up"]
              + auto["activity types needing a decision"] * A_["decision for one activity type (made once, for all papers)"]
              + tot["activities waiting on a decision"] * A_["applying a decision to one activity"])
    scripted = manual - staged * (A_["content item copied by hand"] - A_["content item copied by script (checking only)"]) \
        - q_script * (A_["quiz published and linked by hand"] - A_["quiz linked by script (checking only)"])
    h.append(f"<p>At the guessed unit times below that is about <b>{manual/60:,.0f} hours</b> of hands-on work, "
             f"or about <b>{scripted/60:,.0f} hours</b> if the two scriptable steps (copying from staging, linking quizzes) are scripted. "
             f"Between now and 25 January there are {weeks_left:.1f} weeks: {manual/60/weeks_left:,.0f} hours a week by hand. "
             "Educator consultation and approval time is not in these figures.</p>"
             "<details><summary>Unit times used (edit ASSUMPTIONS in burndown.py)</summary><table>"
             + "".join(f"<tr><td>{k}</td><td class=n>{v} min</td></tr>" for k, v in ASSUMPTIONS.items()) + "</table></details>")

    # Content burndown from snapshots
    h.append("<h2>Activities still to move (from saved snapshots)</h2><table><tr><th>Snapshot</th><th class=n>Activities not yet in place (all types)</th><th class=n>Quizzes not linked</th></tr>"
             + "".join(f"<tr><td>{d}</td><td class=n>{a:,}</td><td class=n>{q:,}</td></tr>" for d, a, q in hist) + "</table>"
             "<p class=note>One row per run of this script. Run it weekly (after re-collecting) and this becomes the activity burndown; "
             "Aoroa's own modified dates are copied from the source course, so there is no earlier history to draw on.</p>")

    # Automation
    groups = [
        ("Scriptable: a script can do the work", [
            ("missing item found in the paper's Aoroa staging copy", "Copy the topic from the 2026 staging course into the 2027 course (Aoroa content API: read the topic and its file, create it in the matching module)."),
            ("quiz: published in Moodle 2027, not linked", "Create the LTI link to the published tool and put it in the Assessments module (Aoroa LTI Advantage links API + content API)."),
            ("quiz: in Moodle 2027, not published", "Publish as an LTI tool in MedMoodle (no core web service for this: a short admin script or one form per quiz), then link as above."),
            ("courses without the Med template sections", "Add 'Mea Hirahira | Essentials' and 'Aromatawai | Assessments' (content API, or a copy of the template course's modules)."),
            ("courses without the Assessments section", "Add the Assessments module (content API)."),
        ]),
        ("Listable: a script finds them, a person decides", [
            ("quiz: only an Aoroa copy (hidden)", "Aoroa quiz copies made by the import. Under the Med rule they move to Moodle 2027 instead; a person checks each and retires the copy."),
            ("quiz: not in Moodle 2027 yet", "Copy from the 2026 Moodle course (backup and restore of the quiz and its question bank) and set dates."),
            ("titles naming an old year (2026 or earlier)", "Rename in bulk once someone has checked the list (some years are correct, e.g. a guideline's date)."),
            ("Moodle label/page leftovers (label_123.html)", "Text boxes from Moodle imported as HTML files: merge into module descriptions or delete."),
            ("direct links to MedMoodle (not LTI)", "Plain links into MedMoodle break or log students into the wrong course; replace with LTI links."),
            ("8.3 short file names (ABCDEF~1.PDF)", "Files whose names were shortened on import: rename."),
            ("courses with quizzes still on default Points grading", "Grade setup still on the default. OPH uses formula grading with the 2027 schemes."),
        ]),
        ("Needs people", [
            ("missing item not in a staging copy", "Not in Aoroa at all, even in staging: import the 2026 course first or build by hand."),
            ("activity types needing a decision", "One decision per Moodle activity type (scheduler, attendance, questionnaire, ...) covers every paper. Deciding these early unblocks the activities below."),
            ("activities waiting on a decision", "Each then needs the decision applied."),
        ]),
    ]
    h.append("<h2>Automation opportunities</h2><p class=note>Counts are from today's snapshot. Every item is listed with its paper in data/automation.csv. "
             "Nothing here has been changed in Aoroa, MedMoodle or Jira.</p>")
    for title, items in groups:
        h.append(f"<h3>{title}</h3><table>" + "".join(
            f"<tr><td class=n style='width:80px'><b>{auto[k]:,}</b></td><td><b>{e(k[0].upper() + k[1:])}</b><br><span class=note>{e(note)}</span></td></tr>"
            for k, note in items) + "</table>")
    # Jira hygiene
    flagged = [p for p in papers if p["check"] and p["check"] != "no ticket"]
    h.append(f"<h3>Jira hygiene (listable)</h3><p>{len(flagged)} tickets disagree with what is in Aoroa/MedMoodle, are overdue or are on hold "
             f"close to teaching; {sum(1 for p in papers if not p['jira'])} papers have no ticket. The readiness report lists them; a script could "
             "post these as comments each week, with your approval.</p>")
    h.append("</div></body></html>")
    return "".join(h)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tickets = json.loads((DATA / "jira_history.json").read_text(encoding="utf-8"))
    papers, rows = A.analyse()
    aoroa = json.loads((DATA / "aoroa_courses.json").read_text(encoding="utf-8"))
    series, rates = ticket_burndown(tickets)
    open_now = sum(v for k, v in series[-1][1].items() if k != "Closed")
    end = TEACHING + dt.timedelta(days=14)
    plan_days = list(weeks(series[0][0], end))
    plan = planned(tickets, plan_days)
    proj = [(TODAY, open_now), (end, max(open_now - rates["close_rate"] * (end - TODAY).days / 7, 0))]
    rem = remaining(papers, rows)
    auto, detail = automation(papers, rows, aoroa)
    hist = save_snapshot(papers)
    (DATA / "burndown.html").write_text(render(tickets, series, rates, plan_days, plan, proj, rem, auto, papers, hist, detail), encoding="utf-8")
    with open(DATA / "automation.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["paper", "jira", "action", "item", "detail"])
        w.writeheader(); w.writerows(detail)
    print(f"tickets {len(tickets)}, open {open_now}, closed {rates['closed']} ({rates['close_rate']:.2f}/wk), "
          f"reached approval {rates['reached_approval']} ({rates['approval_rate']:.2f}/wk)")
    for d, c in series:
        print(d, dict(c))
    for c in COHORTS:
        print(c, dict(rem[c]))
    for k, v in sorted(auto.items(), key=lambda x: -x[1]):
        print(f"{v:6,}  {k}")


if __name__ == "__main__":
    main()
