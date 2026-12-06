#!/usr/bin/env python3
"""
Moodle XML question export -> IMS Common Cartridge 1.1 package of Brightspace quizzes.

    python cc_package.py <moodle-export.xml> -o package.zip [--unit "Automation testing"]
                         [--only "01."] [--title-suffix " (automation test)"]

One quiz per Moodle question category, all inside one unit (module). Images travel inside the
package. Covers multiple choice (single answer), multi-select and true/false; anything else is
listed in the report and left out. Import with the Brightspace course-import API
(POST /d2l/api/le/{v}/import/{orgUnitId}/imports/), e.g. from the Aoroa package-import widget.
Reads and writes local files only.
"""
from __future__ import annotations

import argparse, base64, html, json, re, sys, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote
from xml.sax.saxutils import escape as x, quoteattr as qa

SUPPORTED = {"multichoice", "multichoiceset", "truefalse", "shortanswer", "numerical", "essay"}


def t(el, path):
    n = el.find(path) if el is not None else None
    return (n.text or "").strip() if n is not None and n.text else ""


def clean_cat(s):
    s = re.sub(r"\$(course|cat\d*|system|module)\$", "", s or "").strip("/ ")
    return s.split("/")[-1].strip() if s else ""


def safe(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")[:80] or "file"


class Builder:
    def __init__(self, quiz_map=None):
        self.quiz_map = quiz_map
        self.images: dict[str, bytes] = {}      # web_resources path -> bytes
        self.report: list[dict] = []
        self.notes: list[tuple] = []

    def html_of(self, el, prefix):
        if el is None:
            return ""
        body = t(el, "text")
        files = {f.get("name"): f.text or "" for f in el.findall("file")}
        def swap(m):
            name = unquote(html.unescape(re.sub(r"[?#].*$", "", m.group(1))))
            if name not in files:
                return m.group(0)
            path = f"images/{prefix}_{safe(name)}"
            self.images[path] = base64.b64decode(files[name])
            return "$IMS-CC-FILEBASE$/" + path   # Brightspace resolves FILEBASE to each quiz's own folder
        return re.sub(r"@@PLUGINFILE@@/([^\"'\s>]+)", swap, body)

    def item(self, q, n, qid):
        typ = q.get("type")
        name = t(q, "name/text") or f"Question {n}"
        prefix = f"q{qid}"
        if typ not in SUPPORTED:
            return None, name, typ
        if typ in ("shortanswer", "numerical", "essay"):
            return self.text_item(q, name, typ, prefix), name, typ
        answers = q.findall("answer")
        fr = lambda a: float(a.get("fraction", "0") or 0)
        multiple = typ == "multichoiceset" or (typ == "multichoice" and t(q, "single").lower() in ("false", "0"))
        profile = "cc.multiple_response.v0p1" if multiple else ("cc.true_false.v0p1" if typ == "truefalse" else "cc.multiple_choice.v0p1")
        points = t(q, "defaultgrade") or "1"
        labels, fbs, conds = [], [], []
        for i, a in enumerate(answers, 1):
            aid = f"{prefix}_a{i}"
            text = self.html_of(a, prefix) if typ != "truefalse" else ("True" if t(a, "text").lower() in ("true", "1") else "False")
            labels.append(f'<response_label ident="{aid}"><material><mattext texttype="text/html">{x(text)}</mattext></material></response_label>')
            fb = self.html_of(a.find("feedback"), prefix)
            if fb:
                fbs.append(f'<itemfeedback ident="{aid}_fb"><flow_mat><material><mattext texttype="text/html">{x(fb)}</mattext></material></flow_mat></itemfeedback>')
                conds.append(f'<respcondition continue="Yes"><conditionvar><varequal respident="{prefix}_r">{aid}</varequal></conditionvar><displayfeedback feedbacktype="Response" linkrefid="{aid}_fb"/></respcondition>')
        if multiple:
            parts = "".join(f'<varequal respident="{prefix}_r">{prefix}_a{i}</varequal>' if fr(a) > 0 else
                            f'<not><varequal respident="{prefix}_r">{prefix}_a{i}</varequal></not>' for i, a in enumerate(answers, 1))
            conds.append(f'<respcondition continue="No"><conditionvar><and>{parts}</and></conditionvar><setvar action="Set" varname="SCORE">100</setvar></respcondition>')
        else:
            for i, a in enumerate(answers, 1):
                if fr(a) > 0:
                    conds.append(f'<respcondition continue="No"><conditionvar><varequal respident="{prefix}_r">{prefix}_a{i}</varequal></conditionvar><setvar action="Set" varname="SCORE">{fr(a):g}</setvar></respcondition>')
        gen = self.html_of(q.find("generalfeedback"), prefix)
        if gen:
            fbs.append(f'<itemfeedback ident="general_fb"><flow_mat><material><mattext texttype="text/html">{x(gen)}</mattext></material></flow_mat></itemfeedback>')
            conds.insert(0, f'<respcondition continue="Yes"><conditionvar><other/></conditionvar><displayfeedback feedbacktype="Response" linkrefid="general_fb"/></respcondition>')
        meta = (f'<itemmetadata><qtimetadata><qtimetadatafield><fieldlabel>cc_profile</fieldlabel><fieldentry>{profile}</fieldentry></qtimetadatafield>'
                f'<qtimetadatafield><fieldlabel>cc_weighting</fieldlabel><fieldentry>{x(points)}</fieldentry></qtimetadatafield></qtimetadata></itemmetadata>')
        card = "Multiple" if multiple else "Single"
        shuffle = "No" if t(q, "shuffleanswers") in ("0", "false") else "Yes"
        qtext = self.html_of(q.find("questiontext"), prefix)
        xml = (f'<item ident="{prefix}" title={qa(name)}>{meta}<presentation><material><mattext texttype="text/html">{x(qtext)}</mattext></material>'
               f'<response_lid ident="{prefix}_r" rcardinality="{card}"><render_choice shuffle="{shuffle}">{"".join(labels)}</render_choice></response_lid></presentation>'
               f'<resprocessing><outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>{"".join(conds)}</resprocessing>{"".join(fbs)}</item>')
        return xml, name, typ

    def text_item(self, q, name, typ, prefix):
        """Short answer / numerical -> cc.fib (exact answers); essay -> cc.essay."""
        points = t(q, "defaultgrade") or "1"
        profile = "cc.essay.v0p1" if typ == "essay" else "cc.fib.v0p1"
        meta = (f'<itemmetadata><qtimetadata><qtimetadatafield><fieldlabel>cc_profile</fieldlabel><fieldentry>{profile}</fieldentry></qtimetadatafield>'
                f'<qtimetadatafield><fieldlabel>cc_weighting</fieldlabel><fieldentry>{x(points)}</fieldentry></qtimetadatafield></qtimetadata></itemmetadata>')
        qtext = self.html_of(q.find("questiontext"), prefix)
        conds = []
        if typ != "essay":
            case = "Yes" if t(q, "usecase") == "1" else "No"
            for a in q.findall("answer"):
                ans, fr = t(a, "text"), float(a.get("fraction", "0") or 0)
                if ans and ans != "*" and fr > 0:
                    if "*" in ans:
                        self.notes.append((name, "wildcard answer kept as typed; check accepted answers"))
                    if typ == "numerical" and t(a, "tolerance") not in ("", "0", "0.0"):
                        self.notes.append((name, "numerical tolerance not carried over"))
                    conds.append(f'<respcondition continue="No"><conditionvar><varequal respident="{prefix}_r" case="{case}">{x(ans)}</varequal></conditionvar>'
                                 f'<setvar action="Set" varname="SCORE">{fr:g}</setvar></respcondition>')
        gen = self.html_of(q.find("generalfeedback"), prefix)
        fbs = ""
        if gen:
            fbs = f'<itemfeedback ident="general_fb"><flow_mat><material><mattext texttype="text/html">{x(gen)}</mattext></material></flow_mat></itemfeedback>'
            conds.insert(0, '<respcondition continue="Yes"><conditionvar><other/></conditionvar><displayfeedback feedbacktype="Response" linkrefid="general_fb"/></respcondition>')
        return (f'<item ident="{prefix}" title={qa(name)}>{meta}<presentation><material><mattext texttype="text/html">{x(qtext)}</mattext></material>'
                f'<response_str ident="{prefix}_r" rcardinality="Single"><render_fib><response_label ident="{prefix}_l"/></render_fib></response_str></presentation>'
                f'<resprocessing><outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>{"".join(conds)}</resprocessing>{fbs}</item>')

    def build(self, src: Path, out: Path, unit: str, only: str, suffix: str):
        root = ET.parse(src).getroot()
        cats: dict[str, list] = {}
        cat, n = "", 0
        by_name = {}
        for q in root.iter("question"):
            if q.get("type") == "category":
                cat = clean_cat(t(q, "category/text")) or cat
                continue
            n += 1
            by_name.setdefault(t(q, "name/text"), q)
            cats.setdefault(cat or "General", []).append(q)
        if self.quiz_map:                                   # one quiz per real Moodle quiz, in its own order
            cats = {q["name"]: [by_name[nm] for nm in q["names"] if nm in by_name] for q in self.quiz_map}
        quizzes = []
        # Chapter order, not Moodle's export order ("2." before "10.")
        natural = lambda k: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", k)]
        for ci, (cname, qs) in enumerate(sorted(cats.items(), key=lambda kv: natural(kv[0])), 1):
            if only and not cname.startswith(only):
                continue
            items = []
            for q in qs:
                n += 1
                xml, name, typ = self.item(q, n, f"{ci}_{len(items) + 1}")
                self.report.append({"quiz": cname, "question": name, "type": typ, "included": bool(xml)})
                if xml:
                    items.append(xml)
            # Brightspace's package import keeps only the first 20 questions of a quiz, so split bigger ones
            parts = [items[i:i + 20] for i in range(0, len(items), 20)]
            for pi, part in enumerate(parts, 1):
                label = cname + (f" (part {pi} of {len(parts)})" if len(parts) > 1 else "") + suffix
                quizzes.append((f"r{ci}" + (f"p{pi}" if len(parts) > 1 else ""), label, part))
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            res, org = [], []
            for rid, title, items in quizzes:
                body = (f'<?xml version="1.0" encoding="UTF-8"?>\n<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">'
                        f'<assessment ident="{rid}_a" title={qa(title)}><qtimetadata>'
                        f'<qtimetadatafield><fieldlabel>cc_profile</fieldlabel><fieldentry>cc.exam.v0p1</fieldentry></qtimetadatafield>'
                        f'<qtimetadatafield><fieldlabel>qmd_assessmenttype</fieldlabel><fieldentry>Examination</fieldentry></qtimetadatafield>'
                        f'<qtimetadatafield><fieldlabel>cc_maxattempts</fieldlabel><fieldentry>unlimited</fieldentry></qtimetadatafield>'
                        f'</qtimetadata><section ident="{rid}_s">{"".join(items)}</section></assessment></questestinterop>')
                z.writestr(f"{rid}/assessment.xml", body)
                used = [p for p in self.images if p in body]          # images this quiz shows, stored beside it
                for p in used:
                    z.writestr(f"{rid}/{p}", self.images[p])
                # Brightspace only copies files that belong to webcontent resources, so the images get their own
                # resource, stored at the path the quiz's $IMS-CC-FILEBASE$ resolves to (the quiz's folder).
                res.append(f'<resource identifier="{rid}" type="imsqti_xmlv1p2/imscc_xmlv1p1/assessment"><file href="{rid}/assessment.xml"/>'
                           + (f'<dependency identifierref="{rid}_img"/>' if used else "") + "</resource>")
                if used:
                    res.append(f'<resource identifier="{rid}_img" type="webcontent">' + "".join(f'<file href="{rid}/{p}"/>' for p in used) + "</resource>")
                org.append(f'<item identifier="{rid}_i" identifierref="{rid}"><title>{x(title)}</title></item>')
            manifest = (f'<?xml version="1.0" encoding="UTF-8"?>\n<manifest identifier="moodle2aoroa" '
                        f'xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"><metadata><schema>IMS Common Cartridge</schema>'
                        f'<schemaversion>1.1.0</schemaversion></metadata><organizations><organization identifier="org" structure="rooted-hierarchy">'
                        f'<item identifier="root"><item identifier="unit"><title>{x(unit)}</title>{"".join(org)}</item></item></organization></organizations>'
                        f'<resources>{"".join(res)}</resources></manifest>')
            z.writestr("imsmanifest.xml", manifest)
        return quizzes


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--unit", default="Automation testing")
    ap.add_argument("--only", default="", help="only categories whose name starts with this")
    ap.add_argument("--title-suffix", default="")
    ap.add_argument("--quiz-map", type=Path, help="JSON list of {name, cmid, names:[question names]} to rebuild real quizzes")
    ap.add_argument("--report", type=Path, help="write per-quiz JSON of questions left out")
    a = ap.parse_args(argv)
    b = Builder(json.loads(a.quiz_map.read_text(encoding="utf-8")) if a.quiz_map else None)
    quizzes = b.build(a.src, a.out, a.unit, a.only, a.title_suffix)
    left = [r for r in b.report if not r["included"]]
    print(json.dumps({"quizzes": len(quizzes), "questions": sum(len(i) for _, _, i in quizzes),
                      "left_out": len(left), "images": len(b.images), "package": str(a.out)}))
    if a.report:
        per = {}
        for r in b.report:
            per.setdefault(r["quiz"], {"included": 0, "left_out": []})
            if r["included"]: per[r["quiz"]]["included"] += 1
            elif r["type"] != "description": per[r["quiz"]]["left_out"].append([r["question"], r["type"]])
        for qn, note in b.notes:
            per.setdefault("_notes", []).append([qn, note]) if False else None
        a.report.write_text(json.dumps({"quizzes": per, "notes": b.notes}, indent=1), encoding="utf-8")
    for r in left[:20]:
        print("  left out:", r["quiz"], "|", r["question"], "|", r["type"], file=sys.stderr)


if __name__ == "__main__":
    main()
