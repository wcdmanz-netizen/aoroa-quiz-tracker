"""
Match a list of quizzes that already exist in Aoroa (read from Brightspace by the "Aoroa check" page,
running in someone's own logged-in session) to the tracker's quizzes.

Rows look like: {org_unit_id, offering_code, offering_name, quiz_id, quiz_name, questions}
questions may be None when Brightspace didn't say.
"""
from __future__ import annotations

import difflib
import re

import jira_sync

RANK = {"todo": 0, "doing": 1, "checking": 2, "done": 3}   # middle and dropped are decisions: never touched


def qnorm(s: str) -> str:
    s = (s or "").lower().replace("&", " and ")
    s = re.sub(r"\b(copy|2026|2027)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def paper_targets(papers: list[str], jira: dict[str, dict]) -> dict[str, str]:
    """normalised Aoroa course name -> tracker paper"""
    out: dict[str, str] = {}
    for p in papers:
        names = [c for c, _ in jira_sync.candidates(p)]
        j = jira.get(p)
        if j and j.get("jira_summary"):
            names.insert(0, jira_sync.norm(j["jira_summary"]))
        for n in names:
            out.setdefault(n, p)
    return out


def paper_for(code: str, name: str, targets: dict[str, str]) -> str | None:
    for raw in (code, name):
        n = jira_sync.norm(raw)
        if n in targets:
            return targets[n]
        for t, p in targets.items():                         # e.g. 2027d2_Blood_S1
            if n.startswith(t) and n[len(t):len(t) + 1] in ("_", "-", " ", "("):
                return p
    return None


def match(quizzes: list[dict], jira: dict[str, dict], rows: list[dict]) -> dict:
    papers = sorted({q["paper"] for q in quizzes})
    targets = paper_targets(papers, jira)
    by_paper: dict[str, list[dict]] = {}
    offerings, unmatched_offerings = {}, {}
    for r in rows:
        p = paper_for(str(r.get("offering_code", "")), str(r.get("offering_name", "")), targets)
        key = str(r.get("org_unit_id", ""))
        if p:
            by_paper.setdefault(p, []).append(r)
            offerings[key] = {"paper": p, "code": r.get("offering_code"), "name": r.get("offering_name")}
        else:
            unmatched_offerings[key] = {"code": r.get("offering_code"), "name": r.get("offering_name")}

    found, extra = [], []
    for p, aq in by_paper.items():
        mine = [q for q in quizzes if q["paper"] == p]
        free = {i: qnorm(a.get("quiz_name", "")) for i, a in enumerate(aq)}
        pairs = []
        for q in mine:                                       # exact names first
            n = qnorm(q["quiz"])
            hit = next((i for i, v in free.items() if v == n and n), None)
            if hit is not None:
                pairs.append((q, aq[hit], "same name")); free.pop(hit)
        done_ids = {q["quiz_id"] for q, _, _ in pairs}
        for q in mine:                                       # then close names, best first, one each
            if q["quiz_id"] in done_ids or not free:
                continue
            n = qnorm(q["quiz"])
            best = max(free, key=lambda i: difflib.SequenceMatcher(None, n, free[i]).ratio())
            if difflib.SequenceMatcher(None, n, free[best]).ratio() >= 0.85:
                pairs.append((q, aq[best], "close name")); free.pop(best); done_ids.add(q["quiz_id"])
        for q, a, how in pairs:
            found.append({"quiz_id": q["quiz_id"], "paper": p, "quiz": q["quiz"], "status": q["status"],
                          "aoroa_name": a.get("quiz_name"), "aoroa_code": a.get("offering_code"),
                          "questions": a.get("questions"), "how": how})
        extra += [{"paper": p, "aoroa_name": aq[i].get("quiz_name"), "aoroa_code": aq[i].get("offering_code")} for i in free]

    return {"found": found, "extra": extra, "offerings": len(offerings),
            "unmatched_offerings": list(unmatched_offerings.values())[:200],
            "unmatched_offering_count": len(unmatched_offerings)}


def proposals(found: list[dict], target: str) -> list[dict]:
    """Move forward only. A quiz in Aoroa with no questions yet is 'being moved'."""
    out = []
    for f in found:
        new = "doing" if f["questions"] == 0 else target
        cur = f["status"]
        if cur in RANK and RANK[new] > RANK[cur]:
            out.append({**f, "new_status": new})
    return out
