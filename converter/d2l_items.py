#!/usr/bin/env python3
"""
Moodle question types that Common Cartridge cannot carry -> Brightspace's own QTI dialect
(the format Brightspace writes in its "Export as Brightspace Package" questiondb.xml).

Like-for-like only. The Medical School decided migrated questions must not change type, because a
different type assesses something different. Anything that can't come across unchanged is LEFT OUT and
listed for an academic to review (D2LItems.left), never converted to a near type.

Covers:
    matching (no extra wrong answers) -> Matching (MAT)
    ordering                          -> Ordering (ORD)
    calculated / calculatedsimple     -> Arithmetic, only when it passes the checks in arithmetic()
                                         (plain formula, private uniform datasets, simple tolerance)
Left out for review:
    ddwtos, gapselect, multianswer (cloze), calculatedmulti, matching with extra wrong answers,
    calculated questions that fail a check

The item markup mirrors a real export from otagotest (paper 25921, December 2026): see
tests/d2l_export_reference.md. Reads and writes local files only.

    python d2l_items.py <moodle-export.xml> -o library.zip      # question-library package
"""
from __future__ import annotations

import argparse, html, itertools, json, random, re, sys, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape as x, quoteattr as qa

from cc_package import t, clean_cat

D2L_TYPES = {"matching", "ordering", "calculated", "calculatedsimple"}
NO_MATCH = "no like-for-like question type in Aoroa quizzes: needs an academic to assess or rebuild"
REVIEW_TYPES = {
    "ddwtos": "drag and drop into text: " + NO_MATCH,
    "gapselect": "select missing words: " + NO_MATCH,
    "multianswer": "cloze (embedded answers): " + NO_MATCH,
    "calculatedmulti": "calculated multichoice: " + NO_MATCH,
}
NS = 'xmlns:d2l_2p0="http://desire2learn.com/xsd/d2lcp_v2p0"'


def mat(h):
    return f'<material><mattext texttype="text/html">{x(h)}</mattext></material>'


def flow_mat(h):
    return f"<flow_mat>{mat(h)}</flow_mat>"


def meta(qtype, points):
    f = {"qmd_computerscored": "yes", "qmd_questiontype": qtype, "qmd_weighting": f"{float(points or 1):.9f}"}
    return ("<itemmetadata><qtimetadata>" + "".join(
        f"<qti_metadatafield><fieldlabel>{k}</fieldlabel><fieldentry>{x(v)}</fieldentry></qti_metadatafield>" for k, v in f.items())
        + "</qtimetadata></itemmetadata><itemproc_extension><d2l_2p0:difficulty>1</d2l_2p0:difficulty>"
        "<d2l_2p0:isbonus>no</d2l_2p0:isbonus><d2l_2p0:ismandatory>no</d2l_2p0:ismandatory></itemproc_extension>")


def general_fb(ident, h):
    return f'<itemfeedback ident="{ident}">{mat(h)}</itemfeedback>' if h else ""


def plain(h):
    return html.unescape(re.sub(r"<[^>]+>", "", h or "")).strip()


class D2LItems:
    """Builds one Brightspace-native <item> per supported Moodle question. Unsupported -> None."""

    def __init__(self):
        self.notes: list[tuple[str, str]] = []           # brought across, but check this
        self.left: list[tuple[str, str, str]] = []       # (name, Moodle type, reason): left out for review
        self.n = 0

    def leave(self, q, reason):
        self.left.append((self._name, q.get("type"), reason))
        return None

    def html(self, el):
        # Images inside these types are not carried yet: flag them rather than break them.
        h = t(el, "text") if el is not None else ""
        if "@@PLUGINFILE@@" in h:
            self.notes.append((self._name, "has images: not carried for this question type, add them by hand"))
        return h

    def item(self, q):
        typ = q.get("type")
        if typ not in D2L_TYPES and typ not in REVIEW_TYPES:
            return None
        self._name = t(q, "name/text") or f"Question {self.n + 1}"
        if typ in REVIEW_TYPES:
            return self.leave(q, REVIEW_TYPES[typ])
        self.n += 1
        p = f"QUES_M2A_{self.n}"
        build = {"matching": self.matching, "ordering": self.ordering,
                 "calculated": self.arithmetic, "calculatedsimple": self.arithmetic}[typ]
        body = build(q, p)
        if body is None:
            return None
        qtype, inner = body
        return (f'<item ident="OBJ_{p}" label="{p}" title={qa(self._name)}>{meta(qtype, t(q, "defaultgrade"))}'
                f'{inner}{general_fb(p, self.html(q.find("generalfeedback")))}</item>')

    # ---- Matching: one response_grp per left-hand item, every right-hand answer offered in each ----
    def matching(self, q, p):
        subs = [(self.html(s), t(s, "answer/text")) for s in q.findall("subquestion")]
        lefts = [(l, r) for l, r in subs if plain(l)]
        if not lefts:
            return self.leave(q, "no matching pairs found")
        rights = list(dict.fromkeys(r for _, r in lefts if r))
        extra = [r for l, r in subs if not plain(l) and r and r not in rights]
        if extra:
            # Tested on otagotest (Dec 2026): a match with no choice pointing at it (a Moodle extra wrong answer)
            # makes the import silently drop the whole question. Dropping them would change the difficulty.
            return self.leave(q, "matching with extra wrong answers (" + ", ".join(extra) + "): Aoroa can't import them, "
                                 "and leaving them out changes the question")
        rid = {r: f"{p}_M{i}" for i, r in enumerate(rights, 1)}
        labels = "".join(f'<response_label ident="{rid[r]}">{flow_mat(x_text(r))}</response_label>' for r in rights)
        shuffle = "no" if t(q, "shuffleanswers") in ("0", "false") else "yes"
        grps, conds = [], []
        for i, (l, r) in enumerate(lefts, len(rights) + 1):   # Brightspace numbers choices and matches from one sequence
            c = f"{p}_C{i}"
            grps.append(f'<response_grp respident="{c}" rcardinality="Single">{mat(l)}<render_choice shuffle="{shuffle}">'
                        f'<flow_label class="Block">{labels}</flow_label></render_choice></response_grp>')
            for rr in rights:
                var = "D2L_Correct" if rr == r else "D2L_Incorrect"
                conds.append(f'<respcondition><conditionvar><varequal respident="{c}">{rid[rr]}</varequal></conditionvar>'
                             f'<setvar varname="{var}" action="Add">1</setvar></respcondition>')
        out = ('<outcomes><decvar vartype="Integer" defaultval="0" varname="D2L_Correct" minvalue="0" maxvalue="100" />'
               '<decvar vartype="Integer" defaultval="0" varname="D2L_Incorrect" minvalue="0" maxvalue="100" />'
               '<decvar vartype="Decimal" defaultval="0" varname="que_score" minvalue="0" maxvalue="100" /></outcomes>')
        conds.append('<respcondition><conditionvar><other /></conditionvar><setvar varname="que_score" action="Set">D2L_Correct</setvar></respcondition>')
        return "Matching", (f'<presentation><flow>{mat(self.html(q.find("questiontext")))}'
                            f'<response_extension><d2l_2p0:grading_type>0</d2l_2p0:grading_type></response_extension>{"".join(grps)}</flow></presentation>'
                            f'<resprocessing>{out}{"".join(conds)}</resprocessing>')

    # ---- Ordering: answers are listed in the correct order in Moodle; index = position ----
    def ordering(self, q, p):
        items = [self.html(a) for a in q.findall("answer")]
        if len(items) < 2:
            return self.leave(q, "fewer than two items to order")
        if t(q, "selecttype") not in ("", "ALL") or t(q, "gradingtype") not in ("", "ABSOLUTE_POSITION", "ALL_OR_NOTHING"):
            self.notes.append((self._name, "Moodle used partial-subset or relative-position marking; Aoroa marks each item's position"))
        labels = "".join(f'<response_label ident="{p}_O{i}">{flow_mat(h)}</response_label>' for i, h in enumerate(items, 1))
        conds = "".join(
            f'<respcondition title="Correct Condition"><conditionvar><varequal respident="{p}_O{i}">{i}</varequal></conditionvar>'
            f'<setvar varname="D2L_Correct" action="Add">1</setvar></respcondition>'
            f'<respcondition title="Incorrect Condition"><conditionvar><not><varequal respident="{p}_O{i}">{i}</varequal></not></conditionvar>'
            f'<setvar varname="D2L_Incorrect" action="Add">1</setvar></respcondition>' for i in range(1, len(items) + 1))
        # Brightspace's default ("right minus wrong", grading_type 2), exactly as its own export writes it.
        tail = ('<respcondition><conditionvar><vargte respident="D2L_Incorrect">D2L_Correct</vargte></conditionvar><setvar varname="que_score" action="Set">0</setvar></respcondition>'
                '<respcondition><conditionvar><varlt respident="D2L_Incorrect">D2L_Correct</varlt></conditionvar><setvar varname="que_score" action="Set">D2L_Correct</setvar>'
                '<setvar varname="que_score" action="Subtract">D2L_Incorrect</setvar></respcondition>')
        out = ('<outcomes><decvar vartype="Integer" defaultval="0" varname="D2L_Correct" minvalue="0" maxvalue="100" />'
               '<decvar vartype="Integer" defaultval="0" varname="D2L_Incorrect" minvalue="0" />'
               '<decvar vartype="Integer" defaultval="0" varname="que_score" minvalue="0" /></outcomes>')
        self.notes.append((self._name, "ordering marked right-minus-wrong (Aoroa default); check this matches the Moodle marking"))
        return "Ordering", (f'<presentation><flow>{mat(self.html(q.find("questiontext")))}'
                            f'<response_extension><d2l_2p0:grading_type>2</d2l_2p0:grading_type></response_extension>'
                            f'<response_grp respident="{p}_O" rcardinality="Ordered"><render_choice shuffle="yes"><flow_label class="Block">{labels}</flow_label>'
                            f'</render_choice></response_grp></flow></presentation><resprocessing>{out}{conds}{tail}</resprocessing>')

    # ---- Arithmetic: Moodle {a} placeholders are already Brightspace's syntax ----
    # Aoroa draws fresh random values in min..max at each attempt; Moodle draws from a stored list of
    # pre-generated values. That is the same question only when the values were plain random numbers in the
    # range. Anything set up more particularly is left out for review (Kimberley, Dec 2026: "it depends on how
    # they were set up").
    PLAIN = re.compile(r"[\s\d.+\-*/()]*")

    def calc_problems(self, q, ans, defs, formula):
        """Reasons this calculated question can't come across unchanged ([] = fine)."""
        why = []
        answers = q.findall("answer")
        if len(answers) > 1:
            why.append("more than one answer formula")
        if (ans.get("fraction") or "100") not in ("100", "100.0", "100.0000000"):
            why.append("answer worth less than 100%")
        if t(q, "synchronize") not in ("", "0"):
            why.append("datasets synchronised with other questions")
        if any(t(u, "unit_name") for u in q.findall("units/unit")):
            why.append("uses units")
        if t(ans, "correctanswerformat") == "2":
            why.append("marked to significant figures (Aoroa marks to decimal places)")
        if (t(ans, "tolerancetype") or "1") not in ("1", "2"):
            why.append("geometric tolerance")
        names = re.findall(r"\{([A-Za-z_]\w*)\}", formula)
        bare = re.sub(r"\{[A-Za-z_]\w*\}", "1", formula)
        if not self.PLAIN.fullmatch(bare) or "**" in bare:
            why.append("formula uses functions or symbols beyond + - * / ( ): " + formula)
        ranges = {}
        for d in defs:
            name = t(d, "name/text")
            if t(d, "status/text") not in ("", "private"):
                why.append(f"variable {{{name}}} is a shared dataset")
            if t(d, "distribution/text") not in ("", "uniform"):
                why.append(f"variable {{{name}}} uses a log-uniform distribution")
            try:
                lo, hi, dp = float(t(d, "minimum/text")), float(t(d, "maximum/text")), int(t(d, "decimals/text") or 0)
            except ValueError:
                why.append(f"variable {{{name}}} has no usable range")
                continue
            if lo > hi:
                why.append(f"variable {{{name}}} has minimum above maximum")
            vals = []
            for it in d.findall("dataset_items/dataset_item"):
                try:
                    vals.append(float(t(it, "value")))
                except ValueError:
                    pass
            off = [v for v in vals if not lo - 1e-9 <= v <= hi + 1e-9 or abs(round(v, dp) - v) > 1e-9]
            if off:
                why.append(f"variable {{{name}}} has values set by hand outside its range or decimals (e.g. {off[0]:g})")
            ranges[name] = (lo, hi, dp)
        missing = sorted(set(names) - set(ranges))
        if missing:
            why.append("formula uses variables with no dataset: " + ", ".join(missing))
        if why:
            return why
        # Aoroa will pick any values in the ranges, so the formula must work across all of them:
        # try every combination of the ends (and 0, where the range includes it), then random values.
        edges = [sorted({lo, hi} | ({0.0} if lo <= 0 <= hi else set())) for lo, hi, _ in ranges.values()]
        rnd = random.Random(1)
        combos = list(itertools.islice(itertools.product(*edges), 256))
        combos += [tuple(round(rnd.uniform(lo, hi), dp) for lo, hi, dp in ranges.values()) for _ in range(50)]
        for c in combos:
            env = dict(zip(ranges, c))
            expr = re.sub(r"\{([A-Za-z_]\w*)\}", lambda m: f"({env[m.group(1)]!r})", formula)
            try:
                r = eval(expr, {"__builtins__": {}}, {})   # expr is digits, . + - * / ( ) only (checked above)
                if r != r or r in (float("inf"), float("-inf")):
                    raise ValueError
            except Exception:
                return [f"formula fails for some values in the ranges (e.g. {env})"]
        return []

    def arithmetic(self, q, p):
        ans = q.find("answer")
        if ans is None:
            return self.leave(q, "no answer formula")
        formula = t(ans, "text")
        defs = q.findall("dataset_definitions/dataset_definition")
        why = self.calc_problems(q, ans, defs, formula)
        if why:
            return self.leave(q, "calculated: " + "; ".join(why))
        vars_ = []
        for d in defs:
            lo, hi, dp = t(d, "minimum/text"), t(d, "maximum/text"), t(d, "decimals/text") or "0"
            step = "1" if dp == "0" else f"{10 ** -int(dp):.{int(dp)}f}"
            if float(lo) == float(hi):
                self.notes.append((self._name, f"{{{t(d, 'name/text')}}} is a fixed value: not yet tested in Aoroa"))
            vars_.append(f'<variable name={qa(t(d, "name/text"))}><minvalue>{x(lo)}</minvalue><maxvalue>{x(hi)}</maxvalue>'
                         f'<decimalplaces>{x(dp)}</decimalplaces><step>{step}</step></variable>')
        tol, ttype = t(ans, "tolerance") or "0", t(ans, "tolerancetype") or "1"
        # Moodle tolerance types: 1 relative (fraction of answer), 2 nominal (absolute)
        tol_xml = (f'<tolerance type="percent">{float(tol) * 100:g}</tolerance>' if ttype == "1"
                   else f'<tolerance type="units">{x(tol)}</tolerance>')
        dp = t(ans, "correctanswerlength") or "0"
        self.notes.append((self._name, "Aoroa picks new random values in Moodle's ranges at each attempt: check the ranges suit the question"))
        qt = self.html(q.find("questiontext"))
        return "Arithmetic", (f'<presentation><flow><material><mattext texttype="text/html">{x(qt)}</mattext>'
                              f'<mat_extension>{"".join(vars_)}<formula>{x(formula)}</formula></mat_extension></material>'
                              f'<response_num ident="{p}_NUM" rcardinality="Single" rtiming="no"><render_fib fibtype="Decimal" prompt="Box">'
                              f'<response_label ident="{p}_A1" /></render_fib></response_num>'
                              f'<response_str ident="{p}_STR" rcardinality="Single" rtiming="no"><render_fib fibtype="String" prompt="Box">'
                              f'<response_label ident="{p}_A2" /></render_fib></response_str></flow></presentation>'
                              f'<resprocessing><respcondition title="Single Condition"><respcond_extension><formula>{x(formula)}</formula>'
                              f'<precision type="decimalplaces" d2l_2p0:precision_enforced="no">{x(dp)}</precision>{tol_xml}'
                              f'<units d2l_2p0:worth="0" casesensitive="no" /></respcond_extension>'
                              f'<conditionvar><other /></conditionvar><setvar action="Set">100</setvar></respcondition></resprocessing>')


def x_text(s):
    """Matching answers in Moodle are plain text; Brightspace stores HTML."""
    return f"<p>{x(s)}</p>"


def library_package(items_by_section: dict[str, list[str]], out: Path, title="Moodle migration"):
    """Brightspace question-library package: one library section per quiz."""
    secs = "".join(f'<section ident="SECT_M2A_{i}" title={qa(name)}>{"".join(items)}</section>'
                   for i, (name, items) in enumerate(items_by_section.items(), 1) if items)
    db = f'<?xml version="1.0" encoding="UTF-8"?>\n<questestinterop><objectbank ident="QLIB_M2A" {NS}>{secs}</objectbank></questestinterop>'
    manifest = ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest identifier="D2L_M2A" xmlns:d2l_2p0="http://desire2learn.com/xsd/d2lcp_v2p0" '
                'xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"><resources>'
                '<resource identifier="res_question_library" type="webcontent" d2l_2p0:material_type="d2lquestionlibrary" '
                f'd2l_2p0:link_target="" href="questiondb.xml" title={qa(title)} /></resources></manifest>')
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("imsmanifest.xml", manifest)
        z.writestr("questiondb.xml", db)


def quiz_xml(qid: int, title: str, items: list[str]) -> str:
    """A Brightspace quiz (as its own export writes quiz_d2l_<id>.xml), hidden from students, one attempt."""
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<questestinterop {NS}>'
            f'<assessment d2l_2p0:id="{qid}" title={qa(title)} ident="res_quiz_m2a_{qid}">'
            '<assess_procextension><is_active>no</is_active><d2l_2p0:attempts_allowed>1</d2l_2p0:attempts_allowed></assess_procextension>'
            f'<section ident="CONTAINER_SECTION">{"".join(items)}</section></assessment></questestinterop>')


def quiz_package(quizzes: list[tuple[str, list[str]]], out: Path):
    """Brightspace package of native quizzes (list of (title, items))."""
    res = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, (title, items) in enumerate(quizzes, 1):
            z.writestr(f"quiz_d2l_{i}.xml", quiz_xml(i, title, items))
            res.append(f'<resource identifier="res_quiz_m2a_{i}" type="webcontent" d2l_2p0:material_type="d2lquiz" '
                       f'd2l_2p0:link_target="" href="quiz_d2l_{i}.xml" title={qa(title)} />')
        z.writestr("imsmanifest.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<manifest identifier="D2L_M2A" '
                   'xmlns:d2l_2p0="http://desire2learn.com/xsd/d2lcp_v2p0" xmlns="http://www.imsglobal.org/xsd/imscp_v1p1">'
                   f'<resources>{"".join(res)}</resources></manifest>')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--as-quizzes", action="store_true", help="one quiz per category instead of library sections")
    ap.add_argument("--title-suffix", default="")
    a = ap.parse_args(argv)
    b, secs, cat, report = D2LItems(), {}, "General", []
    for q in ET.parse(a.src).getroot().iter("question"):
        if q.get("type") == "category":
            cat = clean_cat(t(q, "category/text")) or cat
            continue
        it = b.item(q)
        if it:
            secs.setdefault(cat + a.title_suffix, []).append(it)
        report.append([t(q, "name/text"), q.get("type"), bool(it)])
    if a.as_quizzes:
        quiz_package(list(secs.items()), a.out)
    else:
        library_package(secs, a.out)
    print(json.dumps({"items": sum(map(len, secs.values())), "sections": len(secs), "package": str(a.out)}))
    for r in report:
        if r[1] in D2L_TYPES and r[2]:
            print("   OK  ", r[1], "|", r[0], file=sys.stderr)
    for n, note in b.notes:
        print("   check:", n, "|", note, file=sys.stderr)
    for n, typ, why in b.left:
        print("   LEFT OUT for review:", typ, "|", n, "|", why, file=sys.stderr)


if __name__ == "__main__":
    main()
