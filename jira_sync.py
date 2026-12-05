"""
Read-only link between the tracker's papers and Jira (LMSUP, label MedMoodle).

Nothing here writes to Jira: the only call is the issue search (GET).
Live sync runs only when JIRA_EMAIL and JIRA_TOKEN are set; otherwise the tracker keeps
the snapshot it was seeded with.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.parse
import urllib.request

JIRA_SITE = os.environ.get("JIRA_SITE", "https://otagouni.atlassian.net")
JIRA_EMAIL = os.environ.get("JIRA_EMAIL", "")
JIRA_TOKEN = os.environ.get("JIRA_TOKEN", "")
JQL = os.environ.get("JIRA_JQL", "project = LMSUP AND labels = MedMoodle AND issuetype != Epic ORDER BY key")


def norm(s: str) -> str:
    return re.sub(r"^\d{4}", "", s or "").strip("_ ").lower()


def candidates(paper: str):
    """Jira paper names a Moodle course may be called, best first, with the reason."""
    k = norm(paper)
    out = [(k, "exact name")]
    m = re.match(r"^([a-z]*)(\d+)_(.*)$", k)
    if m:
        site, yr, name = m.groups()
        if site == "e":
            out.append((f"d{yr}_{name}", "e (ELM) course = d in Jira"))
        for a, b in (("paeds", "paedsych"), ("surgery", "surg")):
            if name == a:
                out.append((f"{'d' if site == 'e' else site}{yr}_{b}", f"{a} = {b}"))
        if len(yr) == 2 and site in ("d", "c", "w"):
            out.append((f"{site}{yr[0]}_{name}", f"{site}{yr} course matched to {site}{yr[0]}"))
    if "rmip" in k:
        out.append(("r5_rmip", "RMIP course"))
    if "pathstudent" in k:
        out.append(("pathology learning resources", "pathology resources course"))
    if "radiology" in k:
        out.append(("radiology_resources", "radiology resources course"))
    return out


def match(papers: list[str], issues: list[dict]) -> dict[str, dict]:
    """issues: [{key, summary, status, category, assignee}] -> {tracker paper: issue + reason}."""
    by = {norm(i["summary"]): i for i in issues}
    out = {}
    for p in papers:
        for c, why in candidates(p):
            if c in by:
                out[p] = {**by[c], "reason": why}
                break
    return out


def fetch_issues() -> list[dict]:
    """GET-only Jira search. Raises if not configured or Jira refuses."""
    if not (JIRA_EMAIL and JIRA_TOKEN):
        raise RuntimeError("Jira sync not configured")
    auth = base64.b64encode(f"{JIRA_EMAIL}:{JIRA_TOKEN}".encode()).decode()
    issues, token = [], None
    for _ in range(20):
        q = {"jql": JQL, "fields": "summary,status,assignee", "maxResults": "100"}
        if token:
            q["nextPageToken"] = token
        req = urllib.request.Request(f"{JIRA_SITE}/rest/api/3/search/jql?{urllib.parse.urlencode(q)}",
                                     headers={"Authorization": f"Basic {auth}", "Accept": "application/json"},
                                     method="GET")
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        for it in data.get("issues", []):
            f = it.get("fields", {})
            st = f.get("status") or {}
            issues.append({"key": it.get("key", ""), "summary": f.get("summary", ""),
                           "status": st.get("name", ""),
                           "category": (st.get("statusCategory") or {}).get("name", ""),
                           "assignee": (f.get("assignee") or {}).get("displayName", "")})
        token = data.get("nextPageToken")
        if data.get("isLast", True) or not token:
            break
    return issues
