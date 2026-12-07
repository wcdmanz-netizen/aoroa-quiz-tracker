#!/usr/bin/env python3
"""Turn the wizard's open items for a paper into a "ready for teaching" doc that staff can follow.

    python paper_doc.py 2027d4_Surg      # prints Markdown

Reads data/docdata.json (exported from the wizard: each paper's open items, dated titles and top-level units)
and data/checks.json (the post-copy checks: counts, dead links, due dates). Writes data/docs/<code>.md.
Links go straight to the place the work happens: the Aoroa topic, the MedMoodle course, or the wizard.
"""
import json, re, sys
from pathlib import Path

DATA = Path(__file__).parent / "data"
AOROA = "https://aoroa.otago.ac.nz"
MOODLE = "https://medschool.otago.ac.nz"
JIRA = "https://otagouni.atlassian.net/browse/"
WIZARD = AOROA + "/d2l/le/lessons/27981/topics/903698"
TEMPLATE_HINT = re.compile(r"^\S.* \| ")  # template units are "Te reo | English", e.g. "Akoraka | Lectures"
# The order every finished Med paper uses (2027d2_Ethics, 2027d2_PEOLC, 2027d3_Renal, 2027d4_ProfPrac, Dec 2026).
MED_ORDER = ["Mea Hirahira | Essentials", "Aromatawai | Assessments", "Akoraka | Lectures", "Akoraka Tauira | Tutorials",
             "Taiwhaka | Labs", "Rauemi | Resources"]


def topic(ou, tid, text):
    return f"[{text}]({AOROA}/d2l/le/lessons/{ou}/topics/{tid})"


def tid(key):
    return int(key.split(":")[1])


def where(sub):
    # "label_36106.html · Module Information" -> "Module Information"; "Assignments · hidden…" -> "Assignments"
    parts = [p.strip() for p in re.sub(r"<[^>]+>", "", sub).split("\n")[0].split("·")]
    for p in parts:
        if p and not re.search(r"\.html?$|^Aoroa quiz link$|^Moodle ", p) and not p.startswith("hidden"):
            return p.split(". ")[0]
    return ""


def build(code, d, chk, paper):
    ou, m26, m27 = d["ou"], d["moodle26"], d["moodle27"]
    items = [i for i in d["items"] if i["k"] != "setup:wholecopy"]
    by = lambda pre: [i for i in items if i["k"].startswith(pre)]
    pages = by("page:")
    page_ids = {tid(i["k"]) for i in pages}
    roots = [t for _, t in d["roots"]]
    L = []
    w = L.append

    w(f"# {code}: ready for teaching")
    w("")
    w("<?claude block asof?> · <?claude block me?>")
    w("")
    j = paper.get("jira") or {}
    w(f"**{paper['name']}** starts **{paper['starts']}**. Aoroa course: [{code}]({AOROA}/d2l/le/lessons/{ou}). "
      f"Jira: [{j.get('key', 'no ticket')}]({JIRA}{j.get('key', '')}). "
      f"Last year in MedMoodle: [course {m26}]({MOODLE}/course/view.php?id={m26}). MedMoodle 2027: [course {m27}]({MOODLE}/course/view.php?id={m27}).")
    w("")
    w(f"Work down this page from top to bottom and tick each box as you go. Decisions are made in the [migration wizard]({WIZARD}): "
      f"open **{code}**, choose an option, then press **Apply … in Aoroa**. The wizard makes the change for you. "
      "Work marked *by hand* is done in Aoroa or MedMoodle directly.")
    if j.get("due") and paper.get("starts") and j["due"] > paper["starts"]:
        w("")
        w(f"⚠ The Jira ticket is due {j['due']}, after teaching starts on {paper['starts']}.")
    w("")

    # Done
    w("## Already done")
    w("")
    for line in chk["done"]:
        w(f"- {line}")
    w("")

    w("## Your tasks")
    w("")
    n = 0

    def task(text, subs=()):
        w(f"- [ ] {text}")
        for s in subs:
            w(f"  - {s}")

    # Start with the people: every finished Med paper began with a meeting with its convenors.
    n += 1
    w(f"### {n}. Meet the convenors (do this first)")
    w("")
    conv = chk.get("convenors") or []
    task(f"Book a meeting with the paper co-ordinators{' (' + ', '.join(conv) + ')' if conv else ''} and the ELFs. Walk them through this list and agree "
         "the layout, what to keep from 2026, and who makes changes after handover. Finished papers (Ethics, Cases, PEOLC, Renal) were all migrated to the convenors' requirements this way.")
    w("")

    # Structure: finished papers all use the Med order, Essentials first, unused template units hidden.
    n += 1
    w(f"### {n}. Structure (by hand)")
    w("")
    legacy = [r for r in roots if not TEMPLATE_HINT.match(r)]
    task("Arrange [Content](" + f"{AOROA}/d2l/le/lessons/{ou}" + ") in the order finished Med papers use: " + " → ".join(f"**{u}**" for u in MED_ORDER)
         + ". Hide template units the paper doesn't use; don't delete them.")
    if legacy and len(legacy) >= len(roots) / 2:
        task("Move the content out of last year's units into the template units: " + ", ".join(legacy) + ". Hide any unit kept only for reference.")
    if "Mea Hirahira | Essentials" in roots and roots[0] != "Mea Hirahira | Essentials":
        task("Drag **Mea Hirahira | Essentials** to the top. It was added at the bottom.")
    w("")

    # Essentials kit: every finished Med paper has the same pages and tools; the copy only added empty units.
    n += 1
    w(f"### {n}. Essentials and Assessments kit (by hand, drafts below)")
    w("")
    w("Every finished Med paper has the same kit. Copy each page from a finished paper such as "
      f"[2027d2_Ethics]({AOROA}/d2l/le/lessons/43546) and fill in this paper's details.")
    w("")
    kit = chk.get("kit") or {}
    task("**Te Tirohaka Whānui | Overview** page: what the module covers." + (f" Draft: {kit['overview']}" if kit.get("overview") else ""))
    task("**Mōhiohio Aromatawai | Assessments Information** page: a table of each assessment, its type, whether it is required, and its due date.",
         kit.get("assessments", []))
    task("**Tākata | People** page: the first point of contact." + (f" From Jira: {', '.join(conv)}." if conv else ""))
    task("**Kā Pātai Auau | FAQs** page.")
    task("**EchoVideo Section** and **eReserve** (Add Existing → External Tool) in Essentials, and **EchoVideo Section** in **Akoraka | Lectures**.")
    task("**OSCE History** (External Tool) in **Aromatawai | Assessments**.")
    w("")

    if pages:
        n += 1
        w(f"### {n}. Pages imported from Moodle (wizard → Pages, then Tidy-up)")
        w("")
        w("Each page came from a Moodle label. Open it, then click **Preview the converted page** in the wizard. "
          "Converting moves it onto the V5 template but drops its inline styling, so check that the preview still reads well. Then choose one of:")
        w("**Convert to V5**, **Leave as is**, or hide it in Tidy-up (*Moodle leftovers → Hide it*) if its text belongs on another page.")
        w("")
        for i in pages:
            task(topic(ou, tid(i["k"]), i["t"]) + f" ({where(i['sub'])})")
        w("")

    quizzes = by("quiz:")
    if quizzes:
        n += 1
        w(f"### {n}. Quizzes (wizard → Quizzes, then MedMoodle by hand)")
        w("")
        w(f"Med quizzes stay in MedMoodle. For each one, choose **Needed in 2027** or **Not needed** in the wizard. For each needed quiz, "
          f"copy it from [MedMoodle 2026]({MOODLE}/course/view.php?id={m26}) into [MedMoodle 2027]({MOODLE}/course/view.php?id={m27}). "
          "Then publish it as an LTI tool and add the link in Aoroa, in **Aromatawai | Assessments**.")
        w("")
        for i in quizzes:
            task(i["t"])
        w("")

    moodle = by("mdl:")
    if moodle:
        n += 1
        w(f"### {n}. Items in MedMoodle that never reached Aoroa (wizard → Not in staging)")
        w("")
        w(f"These were in [last year's MedMoodle course]({MOODLE}/course/view.php?id={m26}) but not in the staging copy. "
          "For each, choose an option in the wizard, then do the work by hand.")
        w("")
        empty = [r for r in roots if r in chk.get("empty_units", [])]
        for i in moodle:
            if i["g"] == "External tools":
                task(f"**{i['t']}**: add the 2027 link (MedMoodle LTI), or mark it not needed.")
            else:
                hint = f" Probably belongs in **{empty[0]}**, which is empty." if empty and re.search(r"lab", i["t"], re.I) and any("lab" in e.lower() for e in empty) else ""
                task(f"**{i['t']}**: download it from MedMoodle 2026 and add it to Aoroa, or mark it not needed.{hint}")
        w("")

    # Med rule: dead links are removed, not decided. The copy removes them; anything still listed is reported as removed in checks.json.
    dead, codes = [], []
    if chk.get("followups"):
        n += 1
        w(f"### {n}. After the dead links were removed")
        w("")
        for line in chk["followups"]:
            task(line)
        w("")
    if dead or codes:
        n += 1
        w(f"### {n}. Links that go nowhere (wizard → Tidy-up)")
        w("")
        if dead:
            task(f"Remove {len(dead)} dead quiz links. They point at Aoroa quizzes that were never copied, and are hidden from students. In the wizard choose **Remove the dead link** for each, then apply.",
                 [topic(ou, tid(i["k"]), i["t"]) + f" ({where(i['sub'])})" for i in dead])
        for i in codes:
            code_ = re.search(r"\$@[^)]*@\$", i["sub"])
            task(f"*By hand:* fix {topic(ou, tid(i['k']), i['t'])} ({where(i['sub'])}). It still holds a Moodle link code{' (`' + code_.group(0) + '`)' if code_ else ''}. "
                 "Point it at the right Aoroa page or MedMoodle LTI link, or remove it.")
        w("")

    ren = [i for i in by("ren:")]
    if d["dated"] or ren:
        n += 1
        w(f"### {n}. Last year's lectures (by hand)")
        w("")
        if d["dated"]:
            task(f"Move these {len(d['dated'])} lectures into a hidden unit called **2026 Lectures**, as Renal, PEOLC and Ethics did. "
                 "Don't rename them: this year's recordings arrive through the **EchoVideo Section** in **Akoraka | Lectures**. "
                 "Unhide any the convenors want students to keep.",
                 [topic(ou, t_id, t) for t_id, t in d["dated"]])
        for i in ren:
            task(f"{topic(ou, tid(i['k']), i['t'])}: rename for 2027, or keep it if the year is part of the resource's name.")
        w("")

    decide = by("dec:")
    if decide:
        n += 1
        w(f"### {n}. Waiting on a Med-wide decision")
        w("")
        for i in decide:
            sug = re.sub(r"<[^>]+>", "", i["sub"]).split("suggestion:")[-1].strip()
            task(f"**{i['t']}** ({i['g']}): set up once the Med decision for {i['g']} is made. Current thinking: {sug}.")
        w("")

    n += 1
    w(f"### {n}. Before sign-off")
    w("")
    for line in chk["final"]:
        task(line)
    task("Send the convenors a handover email: what was done, any outstanding tasks, and who makes changes from now on. Note it on the Jira ticket "
         "(finished papers say, for example, *Module convenor and other educators are happy with the migration. Handover email sent.*)")
    task(f"In the wizard's **Finish** tab, tick **Reviewed**, then move [{j.get('key', 'the Jira ticket')}]({JIRA}{j.get('key', '')}) to *Awaiting Academic Sign-off*.")
    w("")
    w("## Sign-off")
    w("")
    w("| Role | Name | Date |")
    w("|---|---|---|")
    w("| Learning designer |  |  |")
    w("| IDL review |  |  |")
    w("| Academic sign-off |  |  |")
    return "\n".join(L) + "\n"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    docdata = json.loads((DATA / "docdata.json").read_text(encoding="utf-8"))
    checks = json.loads((DATA / "checks.json").read_text(encoding="utf-8"))
    papers = {p["code"]: p for p in json.loads((DATA / "wizard-data.json").read_text(encoding="utf-8"))["papers"]}
    out = DATA / "docs"
    out.mkdir(exist_ok=True)
    for code in sys.argv[1:] or docdata:
        md = build(code, docdata[code], checks[code], papers[code])
        (out / f"{code}.md").write_text(md, encoding="utf-8")
        print(md)


if __name__ == "__main__":
    main()
