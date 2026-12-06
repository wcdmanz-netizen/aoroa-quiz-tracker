#!/usr/bin/env python3
"""
Moodle quiz questions -> Aoroa (Brightspace) Question Library import files.

    python moodle2bs.py <moodle-export.xml or folder> [...] -o out/

Input:  Moodle XML question exports (Question bank > Export > Moodle XML format).
Output (in out/<source-name>/):
    <category>.csv          one Brightspace import CSV per Moodle question category
    images/                 every image embedded in the questions (upload to the course's
                            Manage Files root as a folder called "images" BEFORE importing)
out/report.csv              every question with a status and the reason
out/needs_human_check.csv   only the CHECK and MANUAL rows (the "error file")
out/summary.json            counts per source and status

Status:  OK      converted; spot-check only
         CHECK   converted, but something specific needs a human to confirm
         MANUAL  NOT converted; rebuild by hand or route via Moodle-in-the-middle

CSV format follows D2L's template (import-quiz-questions 1.39.1 sample):
https://s.brightspace.com/apps/import-quiz-questions/1.39.1/sample/Sample_Question_Import_UTF8.csv
Nothing here talks to Moodle or Aoroa: it only reads files and writes files.
"""
from __future__ import annotations

import argparse, base64, csv, html, json, re, sys
from urllib.parse import unquote
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

__version__ = "0.2.0"
OK, CHECK, MANUAL = "OK", "CHECK", "MANUAL"
RANK = {OK: 0, CHECK: 1, MANUAL: 2}

MANUAL_TYPES = {
    "multianswer": "Cloze/embedded answers: no like-for-like Aoroa type; an academic needs to assess it (Med: don't change question types)",
    "calculated": "Calculated: rebuild as an Arithmetic question with the same formula",
    "calculatedsimple": "Simple calculated: rebuild as an Arithmetic question",
    "calculatedmulti": "Calculated multichoice: rebuild by hand",
    "random": "Random question: make a Question Pool drawing from the matching section",
    "randomsamatch": "Random short-answer matching: rebuild as Matching or a Question Pool",
    "ddwtos": "Drag-and-drop into text: no like-for-like Aoroa type; an academic needs to assess it (Med: don't change question types)",
    "gapselect": "Select missing words: no like-for-like Aoroa type; an academic needs to assess it (Med: don't change question types)",
    "ddimageortext": "Drag-and-drop onto image: rebuild as Hotspot, or Moodle-in-the-middle",
    "ddmarker": "Drag markers: rebuild as Hotspot, or Moodle-in-the-middle",
    "stack": "STACK maths: no Brightspace equivalent; Moodle-in-the-middle",
    "pmatch": "Pattern match: rebuild as Short Answer with regular expressions, check carefully",
    "combined": "Combined question: rebuild by hand",
}


@dataclass
class Result:
    source: str
    category: str
    name: str
    moodle_type: str
    bs_type: str = ""
    status: str = OK
    notes: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)

    def flag(self, status: str, note: str):
        if RANK[status] > RANK[self.status]:
            self.status = status
        self.notes.append(note)


def txt(el, path="text", default=""):
    if el is None:
        return default
    n = el.find(path)
    return (n.text or "").strip() if n is not None and n.text else default


def clean_name(s: str) -> str:
    s = re.sub(r"\$(course|cat\d*|system|module)\$", "", s or "").strip("/ ")
    s = s.split("/")[-1] if s else ""
    return s if s and s.lower() not in ("default", "top") else ""


def safe_file(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")[:80] or "file"


class Converter:
    def __init__(self, out: Path, image_base: str = "images"):
        self.out = out
        self.image_base = image_base.rstrip("/")
        self.results: list[Result] = []

    # ---------- text and images ----------
    def html_of(self, el, r: Result, img_dir: Path, prefix: str) -> str:
        """The element's <text> with @@PLUGINFILE@@ images saved to images/ and rewritten."""
        if el is None:
            return ""
        body = txt(el)
        files = {f.get("name"): f.text or "" for f in el.findall("file")}
        def swap(m):
            name = html.unescape(re.sub(r"[?#].*$", "", m.group(1)))
            name = unquote(name)
            data = files.get(name)
            if data is None:
                r.flag(CHECK, f"image '{name}' is referenced but not in the export")
                return m.group(0)
            img_dir.mkdir(parents=True, exist_ok=True)
            fn = f"{prefix}_{safe_file(name)}"
            (img_dir / fn).write_bytes(base64.b64decode(data))
            r.flag(CHECK, "has images: upload the images folder to Manage Files before importing")
            return f"{self.image_base}/{fn}"
        body = re.sub(r"@@PLUGINFILE@@/([^\"'\s>]+)", swap, body)
        if re.search(r"<video|<audio|<iframe|<object|\.mp4|\.mp3", body, re.I):
            r.flag(CHECK, "contains media or an embed: check it plays in Aoroa")
        if re.search(r"\$\$|\\\(|\\\[|<math", body):
            r.flag(CHECK, "contains maths notation: check it renders in Aoroa")
        if re.search(r"moodle", body, re.I):
            r.flag(CHECK, "mentions Moodle in the text")
        return body

    # ---------- per type ----------
    def convert(self, q, r: Result, img: Path, prefix: str):
        t = r.moodle_type
        H = lambda path, sub=None: self.html_of(q.find(path) if path else sub, r, img, prefix)
        qtext = H("questiontext")
        if not re.sub(r"<[^>]+>|&nbsp;|\s", "", qtext) and "<img" not in qtext:
            r.flag(CHECK, "question text is empty")
            qtext = qtext or "(no question text)"
        points = txt(q, "defaultgrade") or "1"
        try:
            points = f"{float(points):g}"
        except ValueError:
            points = "1"
        head = lambda bs: [["NewQuestion", bs], ["Title", r.name], ["QuestionText", qtext, "HTML"], ["Points", points]]
        tail = []
        hints = [H(None, h) for h in q.findall("hint")]
        if hints and hints[0]:
            tail.append(["Hint", hints[0], "HTML"])
            if len(hints) > 1:
                r.flag(CHECK, f"Moodle had {len(hints)} hints; Brightspace keeps the first")
        gf = H("generalfeedback")
        if gf:
            tail.append(["Feedback", gf, "HTML"])
        answers = q.findall("answer")
        frac = lambda a: float(a.get("fraction", "0") or 0)

        if t == "truefalse":
            r.bs_type = "TF"
            rows = head("TF")
            for a in answers:
                val = txt(a).lower()
                key = "TRUE" if val in ("true", "1", "yes") else "FALSE"
                rows.append([key, f"{frac(a):g}", H(None, a.find("feedback")), "HTML"])
            r.rows = rows + tail

        elif t == "multichoice":
            single = txt(q, "single", "true").lower() in ("true", "1")
            if single:
                r.bs_type = "MC"
                rows = head("MC")
                if any(frac(a) < 0 for a in answers):
                    r.flag(CHECK, "negative marks on wrong answers: Brightspace MC can't penalise, set to 0")
                for a in answers:
                    rows.append(["Option", f"{max(frac(a), 0):g}", H(None, a), "HTML", H(None, a.find("feedback"))])
                if sum(1 for a in answers if frac(a) >= 100) != 1:
                    r.flag(CHECK, "not exactly one fully-correct answer: check the marks")
            else:
                r.bs_type = "MS"
                rows = head("MS") + [["Scoring", "RightAnswers"]]
                pos = [frac(a) for a in answers if frac(a) > 0]
                if len(set(round(p, 2) for p in pos)) > 1:
                    r.flag(CHECK, "correct answers carried different weights in Moodle; Brightspace weighs them equally")
                if any(frac(a) < 0 for a in answers):
                    r.flag(CHECK, "Moodle penalised wrong choices; check the Brightspace scoring method")
                for a in answers:
                    rows.append(["Option", "1" if frac(a) > 0 else "0", H(None, a), "HTML", H(None, a.find("feedback"))])
            if txt(q, "shuffleanswers", "1") in ("0", "false"):
                r.flag(CHECK, "answer order was fixed in Moodle: set 'don't randomise' in Brightspace if it matters")
            r.rows = rows + tail

        elif t == "multichoiceset":
            r.bs_type = "MS"
            rows = head("MS") + [["Scoring", "AllOrNothing"]]
            for a in answers:
                rows.append(["Option", "1" if frac(a) > 0 else "0", H(None, a), "HTML", H(None, a.find("feedback"))])
            r.rows = rows + tail

        elif t in ("shortanswer", "numerical"):
            r.bs_type = "SA"
            rows = head("SA") + [["InputBox", "1", "40"]]
            if t == "shortanswer" and txt(q, "usecase", "0") == "1":
                r.flag(CHECK, "answers were case-sensitive in Moodle")
            for a in answers:
                ans = txt(a)
                if ans in ("", "*"):
                    if ans == "*":
                        r.flag(CHECK, "catch-all '*' answer dropped (it only carried feedback)")
                    continue
                if t == "numerical":
                    tol = txt(a, "tolerance", "0")
                    if tol not in ("", "0", "0.0"):
                        r.flag(CHECK, f"numerical tolerance ±{tol} can't be imported: rebuild as Arithmetic or add accepted values")
                    rows.append(["Answer", f"{frac(a):g}", ans])
                elif "*" in ans:
                    rx = "^" + ".*".join(re.escape(p) for p in ans.split("*")) + "$"
                    rows.append(["Answer", f"{frac(a):g}", rx, "regexp"])
                    r.flag(CHECK, "wildcard answer turned into a regular expression")
                else:
                    rows.append(["Answer", f"{frac(a):g}", ans])
            if t == "numerical" and q.find("units/unit") is not None:
                r.flag(CHECK, "Moodle accepted units: Brightspace will only accept the bare number")
            if len(rows) == 5:
                r.flag(MANUAL, "no usable answers")
            r.rows = rows + tail

        elif t == "matching":
            r.bs_type = "M"
            rows = head("M") + [["Scoring", "EquallyWeighted"]]
            subs = q.findall("subquestion")
            pairs = [(H(None, s), txt(s.find("answer"))) for s in subs]
            real = [(c, m) for c, m in pairs if re.sub(r"<[^>]+>|\s", "", c)]
            extra = [m for c, m in pairs if not re.sub(r"<[^>]+>|\s", "", c)]
            for i, (c, _) in enumerate(real, 1):
                rows.append(["Choice", str(i), c, "HTML"])
            for i, (_, m) in enumerate(real, 1):
                rows.append(["Match", str(i), m])
            if extra:
                r.flag(CHECK, f"{len(extra)} distractor answer(s) without a question can't be imported: add by hand if wanted")
            r.rows = rows + tail

        elif t == "essay":
            r.bs_type = "WR"
            rows = head("WR")
            tmpl = txt(q, "responsetemplate/text")
            if tmpl:
                rows.append(["InitialText", tmpl])
            key = H("graderinfo")
            if key:
                rows.append(["AnswerKey", key, "HTML"])
            if txt(q, "attachments", "0") not in ("0", ""):
                r.flag(CHECK, "students could attach files in Moodle: Written Response can't; consider an Assignment")
            r.rows = rows + tail

        elif t == "ordering":
            r.bs_type = "O"
            rows = head("O") + [["Scoring", "RightMinusWrong"]]
            for a in answers:
                rows.append(["Item", H(None, a), "HTML", ""])
            r.flag(CHECK, "ordering scoring differs between systems: check marks")
            r.rows = rows + tail

        elif t == "description":
            r.bs_type = ""
            r.flag(MANUAL, "description, not a question: add it to the quiz as a Text/Information item")
        else:
            r.flag(MANUAL, MANUAL_TYPES.get(t, f"question type '{t}' has no converter: rebuild by hand"))

    # ---------- files ----------
    def run_file(self, path: Path):
        src = safe_file(path.stem)
        base = self.out / src
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as e:
            print(f"  {path.name}: not valid XML ({e})", file=sys.stderr)
            return
        category, n = "", 0
        by_cat: dict[str, list[Result]] = {}
        for q in root.iter("question"):
            t = q.get("type", "")
            if t == "category":
                category = clean_name(txt(q, "category/text")) or category
                continue
            n += 1
            r = Result(path.name, category or "General", txt(q, "name/text") or f"Question {n}", t)
            try:
                self.convert(q, r, base / "images", f"q{n:04d}")
            except Exception as e:                       # one bad question never stops the run
                r.rows = []
                r.flag(MANUAL, f"converter error: {e}")
            if r.status == MANUAL:
                r.rows = []
            self.results.append(r)
            by_cat.setdefault(r.category, []).append(r)
        for cat, rs in by_cat.items():
            rows = [row for r in rs for row in (r.rows + [[]]) if r.rows]
            if not rows:
                continue
            base.mkdir(parents=True, exist_ok=True)
            with open(base / f"{safe_file(cat)}.csv", "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                for row in rows:
                    w.writerow(row + [""] * (5 - len(row)) if len(row) < 5 else row)
        print(f"  {path.name}: {n} questions in {len(by_cat)} categories")

    def report(self):
        self.out.mkdir(parents=True, exist_ok=True)
        cols = ["source", "category", "question", "moodle_type", "brightspace_type", "status", "notes"]
        def write(name, rs):
            with open(self.out / name, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f); w.writerow(cols)
                for r in rs:
                    w.writerow([r.source, r.category, r.name, r.moodle_type, r.bs_type, r.status, "; ".join(dict.fromkeys(r.notes))])
        write("report.csv", self.results)
        write("needs_human_check.csv", [r for r in self.results if r.status != OK])
        summ = {"version": __version__, "total": len(self.results),
                "by_status": dict(Counter(r.status for r in self.results)),
                "by_source": {s: dict(Counter(r.status for r in self.results if r.source == s))
                              for s in dict.fromkeys(r.source for r in self.results)},
                "manual_types": dict(Counter(r.moodle_type for r in self.results if r.status == MANUAL))}
        (self.out / "summary.json").write_text(json.dumps(summ, indent=2))
        return summ


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("out"))
    ap.add_argument("--image-base", default="images", help="where the images folder will live in Aoroa, e.g. /content/enforced/12345-SANDBOX/images")
    a = ap.parse_args(argv)
    c = Converter(a.out, a.image_base)
    files = [p for i in a.inputs for p in (sorted(i.rglob("*.xml")) if i.is_dir() else [i])]
    for p in files:
        c.run_file(p)
    s = c.report()
    print(json.dumps(s["by_status"]), f"-> {a.out}")


if __name__ == "__main__":
    main()
