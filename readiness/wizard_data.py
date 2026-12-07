#!/usr/bin/env python3
"""Export the snapshot the migration wizard needs: data/wizard-data.json.

    python wizard_data.py

The wizard reads Aoroa live (2027 course, staging copy, links). What it cannot read from inside Aoroa is
MedMoodle, so this file carries last year's Moodle activities for each paper, what the readiness analysis
found for each, the Moodle course ids and published LTI tools, and the Jira ticket. It holds course titles
and activity names: keep it in a staff-only course.
"""
import json, re, sys
from collections import Counter

import analyse as A

DATA = A.DATA


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    papers, rows = A.analyse()
    mcourses, mstate, mlti, aoroa, jira = A.load()
    by_short = {c["shortname"]: c for c in mcourses}
    tools = json.loads((DATA / "moodle_lti_tools.json").read_text(encoding="utf-8")) if (DATA / "moodle_lti_tools.json").exists() else {}

    staging = {}
    for k, v in aoroa.items():
        if (v["course"].get("dept") or "") == "Staging" and isinstance(v.get("items"), list):
            c = v["course"].get("code")
            if c not in staging or len(v["items"]) > len(aoroa[staging[c]]["items"]):
                staging[c] = k
    finders = {}

    def in_staging(src, name):
        if src not in staging:
            return ""
        if src not in finders:
            it = aoroa[staging[src]]["items"]
            finders[src] = A.Finder([i["t"] for i in it] + [i.get("f") or "" for i in it if i["k"] != "M"])
        return finders[src].find(name) or ""

    acts = {}
    for r in rows:
        p = r["paper"]
        src = next(x["source_2026"] for x in papers if x["paper"] == p)
        a = {"t": r["moodle_type"], "g": r["group"], "n": r["activity"], "v": bool(r["visible_2026"]), "s": r["status"], "f": r["found_as"]}
        if r["status"] == "missing":
            a["stg"] = in_staging(src, r["activity"])
        acts.setdefault(p, []).append(a)

    out = {"snapshot": A.TODAY, "types": {}, "papers": []}
    type_counts = Counter(r["moodle_type"] for r in rows if r["status"] == "decide")
    for t, note in A.DECIDE.items():
        out["types"][t] = {"suggested": note, "count": type_counts.get(t, 0)}
    for t, n in type_counts.items():
        out["types"].setdefault(t, {"suggested": "Not decided", "count": n})
    for p in papers:
        m27 = by_short.get(p["paper"])
        m26 = by_short.get(p["source_2026"])
        out["papers"].append({
            "code": p["paper"], "name": p["name"], "aoroa": int(p["aoroa_id"]) if p["aoroa_id"] else None,
            "starts": p["starts"], "dept": p["dept"], "state": p["state"],
            "jira": {"key": p["jira"], "status": p["jira_status"], "due": p["jira_due"]} if p["jira"] else None,
            "check": p["check"],
            "source": p["source_2026"], "staging": int(staging[p["source_2026"]]) if p["source_2026"] in staging else None,
            "moodle26": m26["id"] if m26 else None, "moodle27": m27["id"] if m27 else None,
            "tools": tools.get(str(m27["id"])) if m27 else None,
            "acts": acts.get(p["paper"], []),
        })
    (DATA / "wizard-data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote wizard-data.json: {len(out['papers'])} papers, {sum(len(p['acts']) for p in out['papers'])} activities, "
          f"{(DATA / 'wizard-data.json').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
