#!/usr/bin/env python3
"""Probe package: one tiny quiz per candidate QTI encoding of question types that Common Cartridge has
no profile for (matching, ordering, fill in the blanks, multi short answer). Import it into a practice
paper, then read each quiz's questions back through the API to see which encodings Aoroa keeps.

    python probe_types.py -o probe.zip
"""
import argparse, zipfile
from xml.sax.saxutils import escape as x

def meta(**f):
    return "<itemmetadata><qtimetadata>" + "".join(
        f"<qtimetadatafield><fieldlabel>{k}</fieldlabel><fieldentry>{v}</fieldentry></qtimetadatafield>" for k, v in f.items()
    ) + "</qtimetadata></itemmetadata>"

def mat(h):
    return f'<material><mattext texttype="text/html">{x(h)}</mattext></material>'

OUT = '<outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>'
LEFT = [("France", "Paris"), ("Japan", "Tokyo"), ("Kenya", "Nairobi")]
RIGHT = ["Paris", "Tokyo", "Nairobi", "Sydney"]

def matching_lids(ident, md):
    """Canvas/Blackboard style: one response_lid per left item, each choosing among the right items."""
    pres, conds = mat("<p>Match each country to its capital.</p>"), []
    for i, (l, r) in enumerate(LEFT, 1):
        labels = "".join(f'<response_label ident="{ident}_m{j}">{mat(v)}</response_label>' for j, v in enumerate(RIGHT, 1))
        pres += f'<response_lid ident="{ident}_r{i}" rcardinality="Single">{mat(l)}<render_choice shuffle="Yes">{labels}</render_choice></response_lid>'
        conds.append(f'<respcondition continue="Yes"><conditionvar><varequal respident="{ident}_r{i}">{ident}_m{RIGHT.index(r) + 1}</varequal></conditionvar>'
                     f'<setvar action="Add" varname="SCORE">{100 / len(LEFT):.4f}</setvar></respcondition>')
    return f'<item ident="{ident}" title="Matching">{md}<presentation>{pres}</presentation><resprocessing>{OUT}{"".join(conds)}</resprocessing></item>'

def matching_grp(ident, md):
    """QTI 1.2 response_grp: source labels (match_max) and target labels (match_group)."""
    src = "".join(f'<response_label ident="{ident}_s{i}" match_max="1" match_group="{",".join(f"{ident}_t{j}" for j in range(1, len(RIGHT) + 1))}">{mat(l)}</response_label>'
                  for i, (l, _) in enumerate(LEFT, 1))
    tgt = "".join(f'<response_label ident="{ident}_t{j}">{mat(v)}</response_label>' for j, v in enumerate(RIGHT, 1))
    conds = "".join(f'<respcondition continue="Yes"><conditionvar><varsubset respident="{ident}_r">{ident}_s{i},{ident}_t{RIGHT.index(r) + 1}</varsubset></conditionvar>'
                    f'<setvar action="Add" varname="SCORE">{100 / len(LEFT):.4f}</setvar></respcondition>' for i, (_, r) in enumerate(LEFT, 1))
    return (f'<item ident="{ident}" title="Matching">{md}<presentation>{mat("<p>Match each country to its capital.</p>")}'
            f'<response_grp ident="{ident}_r" rcardinality="Multiple"><render_choice shuffle="Yes">{src}{tgt}</render_choice></response_grp></presentation>'
            f'<resprocessing>{OUT}{conds}</resprocessing></item>')

ORDER = ["Atom", "Cell", "Organ", "Organism"]
def ordering(ident, md):
    labels = "".join(f'<response_label ident="{ident}_o{i}">{mat(v)}</response_label>' for i, v in enumerate(ORDER, 1))
    cond = "".join(f'<varequal respident="{ident}_r" index="{i}">{ident}_o{i}</varequal>' for i in range(1, len(ORDER) + 1))
    return (f'<item ident="{ident}" title="Ordering">{md}<presentation>{mat("<p>Put these in order, smallest first.</p>")}'
            f'<response_lid ident="{ident}_r" rcardinality="Ordered"><render_choice shuffle="Yes">{labels}</render_choice></response_lid></presentation>'
            f'<resprocessing>{OUT}<respcondition><conditionvar><and>{cond}</and></conditionvar><setvar action="Set" varname="SCORE">100</setvar></respcondition></resprocessing></item>')

def fib(ident, md):
    """Text and blanks interleaved: 'The [blank] is the powerhouse of the cell, and the [blank] holds the DNA.'"""
    pres = (mat("The ") + f'<response_str ident="{ident}_b1" rcardinality="Single"><render_fib fibtype="String" prompt="Box" columns="15"><response_label ident="{ident}_l1"/></render_fib></response_str>'
            + mat(" is the powerhouse of the cell, and the ") + f'<response_str ident="{ident}_b2" rcardinality="Single"><render_fib fibtype="String" prompt="Box" columns="15"><response_label ident="{ident}_l2"/></render_fib></response_str>'
            + mat(" holds the DNA."))
    conds = "".join(f'<respcondition continue="Yes"><conditionvar><varequal respident="{ident}_b{i}" case="No">{a}</varequal></conditionvar><setvar action="Add" varname="SCORE">50</setvar></respcondition>'
                    for i, a in ((1, "mitochondrion"), (2, "nucleus")))
    return f'<item ident="{ident}" title="Fill in the blanks">{md}<presentation><flow>{pres}</flow></presentation><resprocessing>{OUT}{conds}</resprocessing></item>'

def msa(ident, md):
    """One question, two separate answer boxes."""
    pres = mat("<p>Name the two largest planets.</p>") + "".join(
        f'<response_str ident="{ident}_b{i}" rcardinality="Single"><render_fib fibtype="String" prompt="Box" columns="20"><response_label ident="{ident}_l{i}"/></render_fib></response_str>' for i in (1, 2))
    conds = "".join(f'<respcondition continue="Yes"><conditionvar><or><varequal respident="{ident}_b1" case="No">{a}</varequal><varequal respident="{ident}_b2" case="No">{a}</varequal></or></conditionvar>'
                    f'<setvar action="Add" varname="SCORE">50</setvar></respcondition>' for a in ("Jupiter", "Saturn"))
    return f'<item ident="{ident}" title="Multi short answer">{md}<presentation>{pres}</presentation><resprocessing>{OUT}{conds}</resprocessing></item>'

# (quiz title, item builder, metadata) -- metadata variants: none, D2L question-type label, CC-style profile
VARIANTS = [
    ("P01 matching lids, no profile", matching_lids, ""),
    ("P02 matching lids, qmd Matching", matching_lids, meta(qmd_questiontype="Matching")),
    ("P03 matching lids, canvas profile", matching_lids, meta(question_type="matching_question")),
    ("P04 matching grp, no profile", matching_grp, ""),
    ("P05 matching grp, qmd Matching", matching_grp, meta(qmd_questiontype="Matching")),
    ("P06 ordering, no profile", ordering, ""),
    ("P07 ordering, qmd Ordering", ordering, meta(qmd_questiontype="Ordering")),
    ("P08 fib, no profile", fib, ""),
    ("P09 fib, qmd Fill in the Blanks", fib, meta(qmd_questiontype="Fill in the Blanks")),
    ("P10 fib, cc.fib profile", fib, meta(cc_profile="cc.fib.v0p1")),
    ("P11 msa, no profile", msa, ""),
    ("P12 msa, qmd Multi-Short Answer", msa, meta(qmd_questiontype="Multi-Short Answer")),
]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("-o", "--out", required=True); a = ap.parse_args()
    res, org = [], []
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, (title, fn, md) in enumerate(VARIANTS, 1):
            rid = f"p{i:02d}"
            body = (f'<?xml version="1.0" encoding="UTF-8"?>\n<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">'
                    f'<assessment ident="{rid}_a" title="{x(title)}"><qtimetadata><qtimetadatafield><fieldlabel>cc_profile</fieldlabel>'
                    f'<fieldentry>cc.exam.v0p1</fieldentry></qtimetadatafield></qtimetadata><section ident="{rid}_s">{fn(rid + "_q", md)}</section></assessment></questestinterop>')
            z.writestr(f"{rid}/assessment.xml", body)
            res.append(f'<resource identifier="{rid}" type="imsqti_xmlv1p2/imscc_xmlv1p1/assessment"><file href="{rid}/assessment.xml"/></resource>')
            org.append(f'<item identifier="{rid}_i" identifierref="{rid}"><title>{x(title)}</title></item>')
        z.writestr("imsmanifest.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<manifest identifier="probe" xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1">'
                   '<metadata><schema>IMS Common Cartridge</schema><schemaversion>1.1.0</schemaversion></metadata><organizations><organization identifier="org" structure="rooted-hierarchy">'
                   f'<item identifier="root"><item identifier="unit"><title>Question type probe (automation test)</title>{"".join(org)}</item></item></organization></organizations>'
                   f'<resources>{"".join(res)}</resources></manifest>')
    print(len(VARIANTS), "probe quizzes ->", a.out)

if __name__ == "__main__":
    main()
