#!/usr/bin/env python3
"""Checks d2l_items keeps to the like-for-like rule: which questions come across and which are left out.

Made-up questions only.   python tests/test_d2l_rules.py   (or pytest)
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from d2l_items import D2LItems  # noqa: E402


def ds(name, lo="1", hi="10", dp="0", values=("3",), status="private", dist="uniform"):
    items = "".join(f"<dataset_item><number>{i}</number><value>{v}</value></dataset_item>" for i, v in enumerate(values, 1))
    return (f"<dataset_definition><status><text>{status}</text></status><name><text>{name}</text></name><type>calculated</type>"
            f"<distribution><text>{dist}</text></distribution><minimum><text>{lo}</text></minimum><maximum><text>{hi}</text></maximum>"
            f"<decimals><text>{dp}</text></decimals><dataset_items>{items}</dataset_items></dataset_definition>")


def calc(formula="{a}+{b}", defs=None, tol="0.01", ttype="1", fmt="1", extra="", answers=1, sync="0", typ="calculated"):
    defs = defs if defs is not None else ds("a") + ds("b")
    a = (f'<answer fraction="100"><text>{formula}</text><tolerance>{tol}</tolerance><tolerancetype>{ttype}</tolerancetype>'
         f"<correctanswerformat>{fmt}</correctanswerformat><correctanswerlength>2</correctanswerlength></answer>") * answers
    return ET.fromstring(f'<question type="{typ}"><name><text>q</text></name><questiontext><text>What is it?</text></questiontext>'
                         f"<synchronize>{sync}</synchronize>{a}{extra}<dataset_definitions>{defs}</dataset_definitions></question>")


def matching(extra=False):
    subs = "".join(f"<subquestion><text>{l}</text><answer><text>{r}</text></answer></subquestion>"
                   for l, r in [("France", "Paris"), ("Japan", "Tokyo")] + ([("", "Sydney")] if extra else []))
    return ET.fromstring(f'<question type="matching"><name><text>m</text></name><questiontext><text>Match</text></questiontext>{subs}</question>')


def simple(typ):
    return ET.fromstring(f'<question type="{typ}"><name><text>x</text></name><questiontext><text>x</text></questiontext></question>')


CASES = [
    ("plain calculated", calc(), True),
    ("relative tolerance, nominal tolerance", calc(ttype="2"), True),
    ("decimals in range", calc(defs=ds("a", "0.5", "2.5", "1", ("1.5", "2.0")) + ds("b")), True),
    ("division, range excludes zero", calc("{a}/{b}"), True),
    ("division, range includes zero", calc("{a}/{b}", defs=ds("a") + ds("b", "-5", "5")), False),
    ("function in formula", calc("sqrt({a})+{b}"), False),
    ("pi()", calc("pi()*{a}*{b}"), False),
    ("shared dataset", calc(defs=ds("a", status="shared") + ds("b")), False),
    ("synchronised", calc(sync="1"), False),
    ("log-uniform", calc(defs=ds("a", dist="loguniform") + ds("b")), False),
    ("hand-set value outside range", calc(defs=ds("a", values=("3", "42")) + ds("b")), False),
    ("hand-set value with extra decimals", calc(defs=ds("a", values=("3.25",)) + ds("b")), False),
    ("significant figures", calc(fmt="2"), False),
    ("geometric tolerance", calc(ttype="3"), False),
    ("units", calc(extra="<units><unit><multiplier>1</multiplier><unit_name>kg</unit_name></unit></units>"), False),
    ("two answers", calc(answers=2), False),
    ("variable with no dataset", calc("{a}+{c}"), False),
    ("calculated simple", calc(typ="calculatedsimple"), True),
    ("calculated multichoice", calc(typ="calculatedmulti"), False),
    ("matching", matching(), True),
    ("matching with extra wrong answer", matching(extra=True), False),
    ("drag into text", simple("ddwtos"), False),
    ("select missing words", simple("gapselect"), False),
    ("cloze", simple("multianswer"), False),
]


def test_rules():
    bad = []
    for label, q, expect in CASES:
        b = D2LItems()
        got = b.item(q) is not None
        if got != expect or (not got and not b.left):
            bad.append(f"{label}: expected {'kept' if expect else 'left out'}, got {'kept' if got else 'left out'} {b.left}")
    assert not bad, "\n".join(bad)


if __name__ == "__main__":
    for label, q, expect in CASES:
        b = D2LItems()
        got = b.item(q) is not None
        print("ok  " if got == expect else "FAIL", "kept     " if got else "left out ", label, "|", b.left[0][2] if b.left else "")
    test_rules()
