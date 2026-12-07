#!/usr/bin/env python3
"""Build the control panel's two data files from data/progress/*.json and data/validation/*.json.

    python dashboard_data.py      # writes data/dashboard/stages.json and data/dashboard/checks.json
"""
import html, json
from pathlib import Path

DATA = Path(__file__).parent / "data"
STAGES = [("copy", "1. Copy"), ("tidy", "2. Tidy"), ("quizzes", "3. Quizzes"), ("kit", "4. Essentials"), ("validate", "5. Check"), ("signoff", "6. Sign-off")]
WORD = {"PASS": "Pass", "FAIL": "Fix", "HAND": "Needs a person", "INFO": "For information"}
out = DATA / "dashboard"
out.mkdir(exist_ok=True)
stages, checks = [], []
for p in sorted((DATA / "progress").glob("*.json")):
    pr = json.loads(p.read_text(encoding="utf-8"))
    v = json.loads((DATA / "validation" / f"{pr['code']}.json").read_text(encoding="utf-8"))
    s = v["summary"]
    for i, (key, label) in enumerate(STAGES):
        st = pr["stages"][key]
        if key == "validate":   # the check's own status comes from the report
            st = {"status": "done" if not s["FAIL"] else "partial",
                  "note": f"{s['PASS']} pass, {s['FAIL']} to fix, {s['HAND']} need a person (checked {v['aoroa_at'][:10]})."}
        stages.append({"paper": pr["title"], "code": pr["code"], "jira": pr["jira"], "step": i + 1, "stage": label,
                       "status": st["status"], "note": st.get("note", "")})
    for r in v["rows"]:
        checks.append({"paper": pr["title"], "item": html.unescape(r["item"]), "check": r["check"],
                       "result": WORD[r["status"]], "detail": html.unescape(r["detail"])})
(out / "stages.json").write_text(json.dumps(stages, ensure_ascii=False, indent=0), encoding="utf-8")
(out / "checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=0), encoding="utf-8")
print(len(stages), "stages,", len(checks), "checks")
