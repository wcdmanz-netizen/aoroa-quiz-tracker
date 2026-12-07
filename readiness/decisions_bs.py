"""Build the staff decisions page that lives in its own course on the Brightspace test site.

    python decisions_bs.py <forumId> <topicId>    # writes data/out/decisions_bs.html from data/m2b_report.json

The page runs inside Aoroa as the signed-in person: it shows what the test run replicated, groups what is left
into decisions (one per paper and kind of item), and saves each answer as a post in a discussion topic of the
practice paper, so there is no extra login and only people enrolled in that paper can see or answer.
"""
import json, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = json.loads((HERE / "data" / "m2b_report.json").read_text(encoding="utf-8"))
OU, FORUM, TOPIC = 25928, int(sys.argv[1]), int(sys.argv[2])   # test-site course "Med migration decisions test run"

KINDS = {  # Moodle kind → (what it is, question, options)
    "quiz": ("Quizzes", "These quizzes stay in MedMoodle. Claude left a hidden placeholder for each. Link them once the 2027 quizzes are set up?",
             ["Yes, Claude links them", "Some aren't needed (say which)", "Discuss with convenor"]),
    "questionnaire": ("Questionnaires", "Moodle questionnaires don't copy across automatically. What should happen to them?",
                      ["Rebuild as Brightspace surveys", "Keep them in MedMoodle", "Not needed in 2027"]),
    "lti": ("Recordings and readings tools", "Recordings and readings come through EchoVideo and eReserve in Aoroa. Add them?",
            ["Yes, Claude adds EchoVideo and eReserve", "Only one of them (say which)", "Not needed"]),
    "groupselect": ("Group sign-up", "Students chose their own groups in Moodle. Set this up in Aoroa?",
                    ["Yes, Brightspace self-enrol groups", "Staff assign groups instead", "Not needed"]),
    "attendance": ("Attendance", "Moodle recorded attendance here. How should 2027 do it?",
                   ["Brightspace Attendance", "Handled outside the LMS", "Not needed"]),
    "forum": ("Forums", "Moodle forums don't copy across automatically. What should replace them?",
              ["Brightspace discussions", "Announcements only", "Not needed"]),
    "turnitintooltwo": ("Turnitin assignments", "Turnitin assignments don't copy across. How should students submit?",
                        ["Aoroa assignment with Turnitin", "Aoroa assignment, no Turnitin", "Not needed"]),
    "assign": ("Assignment settings", "These assignments came across, but a Moodle setting (a grading scale or a restriction) didn't. Recreate it?",
               ["Yes, set it up as in Moodle", "The simpler version is fine"]),
    "url": ("Links into MedMoodle", "These links point back into MedMoodle. Keep them?",
            ["Keep them", "Replace (put the new link in the note)", "Remove them"]),
    "resource": ("Files too large to upload", "These files (mostly videos) were too big for the automatic upload. What should happen to them?",
                 ["Upload them by hand", "Move them to EchoVideo", "Not needed"]),
    "folder": ("Folders", "These folders didn't come across completely. What should happen to them?",
               ["Claude retries them", "Upload by hand", "Not needed"]),
    "other": ("Other Moodle activities", "These Moodle activities (SCORM, H5P, books, checklists and the like) have no automatic equivalent. What should happen to them?",
              ["Rebuild by hand", "Not needed in 2027", "Discuss with convenor"]),
}
groups = defaultdict(list)
for t in R["todo"]:
    k = t["module"] if t["module"] in KINDS else "other"
    groups[(t["code"], k)].append({"name": t["name"], "unit": t["unit"], "why": t["detail"]})
for p in R["papers"]:
    if p.get("placeholder"):
        groups[(p["code"], "quiz")] = [{"name": f"{p['placeholder']} quiz placeholder(s)", "unit": "", "why": "hidden in test"}]
decisions = []
for (code, k), items in sorted(groups.items()):
    what, q, opts = KINDS[k]
    decisions.append({"id": f"{code}:{k}", "k": k, "paper": code, "kind": what, "question": q, "options": opts, "items": items[:60], "count": len(items)})
# One rule per kind of item for every paper; a paper's own answer overrides it.
by_kind = defaultdict(list)
for d in decisions: by_kind[d["k"]].append(d)
rules = [{"id": f"ALL:{k}", "k": k, "paper": "All papers", "kind": KINDS[k][0], "question": KINDS[k][1], "options": KINDS[k][2],
          "items": [{"name": f"{d['paper']}: {d['count']}", "unit": "", "why": ""} for d in ds], "count": sum(d["count"] for d in ds)}
         for k, ds in sorted(by_kind.items(), key=lambda kv: -sum(d["count"] for d in kv[1]))]
for p in R["papers"]:
    if "items" not in p and "not empty" in (p.get("note") or ""):
        decisions.append({"id": f"{p['code']}:notempty", "paper": p["code"], "kind": "Test course already in use",
                          "question": "This paper's test course already had content, so Claude left it alone. Build into it anyway?",
                          "options": ["Yes, wipe the test course and build", "No, leave it"], "items": [], "count": 0, "k": "notempty"})
papers = [{k: p.get(k) for k in ("code", "ou", "items", "replicated", "placeholder", "partial", "not replicated", "error", "share", "note")} for p in R["papers"]]
for p in papers:
    if p["note"] and "not empty" not in p["note"] and "not found" not in p["note"]: p["note"] = "build failed: Claude is retrying it"
    elif p["note"] and "not empty" in p["note"]: p["note"] = "test course already in use: left alone"
data = {"ou": OU, "forum": FORUM, "topic": TOPIC, "totals": R["totals"], "papers": papers, "rules": rules, "decisions": decisions}
tpl = (HERE / "decisions_bs.html").read_text(encoding="utf-8")
out = tpl.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
(HERE / "data" / "out" / "decisions_bs.html").write_text(out, encoding="utf-8")
print(len(papers), "papers,", len(rules), "rules,", len(decisions), "decisions,", len(out), "bytes")
