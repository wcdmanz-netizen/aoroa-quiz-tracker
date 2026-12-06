#!/usr/bin/env python3
"""Writes all-types.xml: a made-up Moodle question bank with one question of every common type.

The content is invented general knowledge (no real assessment content), so it is safe to keep in the repo.
Use it to test the converter and what Aoroa keeps after import:

    python make_all_types.py            -> all-types.xml beside this file
"""
from pathlib import Path

# 1x1 PNG (teal) for the image-based types
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkqPpfDwAEVwH+ZOnQ7wAAAABJRU5ErkJggg=="


def q(typ, name, text, body, grade="1"):
    return f"""
  <question type="{typ}">
    <name><text>{name}</text></name>
    <questiontext format="html"><text><![CDATA[{text}]]></text></questiontext>
    <generalfeedback format="html"><text><![CDATA[<p>General feedback for {name}.</p>]]></text></generalfeedback>
    <defaultgrade>{grade}</defaultgrade><penalty>0.3333333</penalty><hidden>0</hidden>{body}
  </question>"""


def ans(frac, text, fb=""):
    return f'<answer fraction="{frac}" format="html"><text><![CDATA[{text}]]></text><feedback format="html"><text><![CDATA[{fb}]]></text></feedback></answer>'


QUESTIONS = [
    q("multichoice", "T01 Multiple choice (one answer)", "<p>Which planet is closest to the Sun?</p>",
      "<single>true</single><shuffleanswers>true</shuffleanswers><answernumbering>abc</answernumbering>"
      + ans(100, "Mercury", "Correct.") + ans(0, "Venus", "Second closest.") + ans(0, "Mars") + ans(0, "Earth")),
    q("multichoice", "T02 Multiple choice (several answers, partial marks)", "<p>Which of these are mammals? Choose two.</p>",
      "<single>false</single><shuffleanswers>true</shuffleanswers>"
      + ans(50, "Whale") + ans(50, "Bat") + ans(-50, "Shark") + ans(-50, "Penguin"), "2"),
    q("multichoiceset", "T03 All-or-nothing multiple choice", "<p>Which are primary colours of light?</p>",
      "<shuffleanswers>1</shuffleanswers>" + ans(100, "Red") + ans(100, "Green") + ans(100, "Blue") + ans(0, "Yellow")),
    q("truefalse", "T04 True or false", "<p>Water boils at 100 °C at sea level.</p>",
      ans(100, "true", "Yes.") + ans(0, "false", "It does.")),
    q("shortanswer", "T05 Short answer", "<p>What is the chemical symbol for gold?</p>",
      "<usecase>0</usecase>" + ans(100, "Au") + ans(0, "*", "Look up element 79.")),
    q("shortanswer", "T06 Short answer with wildcard", "<p>Name the largest ocean.</p>",
      "<usecase>0</usecase>" + ans(100, "*Pacific*")),
    q("numerical", "T07 Numerical with tolerance", "<p>How many days in a leap year?</p>",
      '<answer fraction="100" format="moodle_auto_format"><text>366</text><feedback format="html"><text></text></feedback><tolerance>0</tolerance></answer>'),
    q("numerical", "T08 Numerical with a range", "<p>Give pi to two decimal places.</p>",
      '<answer fraction="100" format="moodle_auto_format"><text>3.14</text><feedback format="html"><text></text></feedback><tolerance>0.005</tolerance></answer>'),
    q("essay", "T09 Essay", "<p>Describe the water cycle in a short paragraph.</p>",
      '<responseformat>editor</responseformat><responserequired>1</responserequired><responsefieldlines>10</responsefieldlines>'
      '<attachments>0</attachments><graderinfo format="html"><text><![CDATA[<p>Mentions evaporation, condensation, precipitation.</p>]]></text></graderinfo>'
      '<responsetemplate format="html"><text></text></responsetemplate>', "5"),
    q("matching", "T10 Matching", "<p>Match each country to its capital.</p>",
      "<shuffleanswers>true</shuffleanswers>"
      '<subquestion format="html"><text><![CDATA[<p>France</p>]]></text><answer><text>Paris</text></answer></subquestion>'
      '<subquestion format="html"><text><![CDATA[<p>Japan</p>]]></text><answer><text>Tokyo</text></answer></subquestion>'
      '<subquestion format="html"><text><![CDATA[<p>Kenya</p>]]></text><answer><text>Nairobi</text></answer></subquestion>'
      '<subquestion format="html"><text></text><answer><text>Sydney</text></answer></subquestion>', "3"),
    q("ordering", "T11 Ordering", "<p>Put these in order, smallest first.</p>",
      "<layouttype>VERTICAL</layouttype><selecttype>ALL</selecttype><selectcount>0</selectcount><gradingtype>ABSOLUTE_POSITION</gradingtype>"
      + ans(1, "Atom") + ans(2, "Cell") + ans(3, "Organ") + ans(4, "Organism"), "4"),
    q("ddwtos", "T12 Drag and drop into text", "<p>The [[1]] is the powerhouse of the cell, and the [[2]] holds the DNA.</p>",
      "<shuffleanswers>1</shuffleanswers>"
      "<dragbox><text>mitochondrion</text><group>1</group></dragbox>"
      "<dragbox><text>nucleus</text><group>1</group></dragbox>"
      "<dragbox><text>ribosome</text><group>1</group></dragbox>", "2"),
    q("gapselect", "T13 Select missing words", "<p>Ice is [[1]] and steam is [[2]].</p>",
      "<shuffleanswers>1</shuffleanswers>"
      "<selectoption><text>solid</text><group>1</group></selectoption>"
      "<selectoption><text>gas</text><group>1</group></selectoption>"
      "<selectoption><text>liquid</text><group>1</group></selectoption>", "2"),
    q("multianswer", "T14 Cloze (embedded answers)",
      "<p>The capital of Italy is {1:MULTICHOICE:=Rome~Milan~Naples} and 6 x 7 = {1:NUMERICAL:=42:0}. "
      "The opposite of hot is {1:SHORTANSWER:=cold}.</p>", "", "3"),
    q("calculated", "T15 Calculated", "<p>What is {a} + {b}?</p>",
      '<synchronize>0</synchronize><single>0</single><shuffleanswers>1</shuffleanswers>'
      '<answer fraction="100"><text>{a}+{b}</text><tolerance>0.01</tolerance><tolerancetype>1</tolerancetype>'
      '<correctanswerformat>1</correctanswerformat><correctanswerlength>2</correctanswerlength><feedback format="html"><text></text></feedback></answer>'
      '<dataset_definitions>'
      '<dataset_definition><status><text>private</text></status><name><text>a</text></name><type>calculated</type>'
      '<distribution><text>uniform</text></distribution><minimum><text>1</text></minimum><maximum><text>10</text></maximum>'
      '<decimals><text>0</text></decimals><itemcount>1</itemcount><dataset_items><dataset_item><number>1</number><value>3</value></dataset_item></dataset_items><number_of_items>1</number_of_items></dataset_definition>'
      '<dataset_definition><status><text>private</text></status><name><text>b</text></name><type>calculated</type>'
      '<distribution><text>uniform</text></distribution><minimum><text>1</text></minimum><maximum><text>10</text></maximum>'
      '<decimals><text>0</text></decimals><itemcount>1</itemcount><dataset_items><dataset_item><number>1</number><value>4</value></dataset_item></dataset_items><number_of_items>1</number_of_items></dataset_definition>'
      '</dataset_definitions>'),
    q("multichoice", "T16 Multiple choice with an image",
      '<p>What colour is this square?</p><p><img src="@@PLUGINFILE@@/square.png" alt="A coloured square" width="40" height="40"></p>',
      f'<single>true</single><shuffleanswers>false</shuffleanswers>'
      + ans(100, "Teal") + ans(0, "Red") + ans(0, "Yellow")).replace(
        "</text></questiontext>", f'</text><file name="square.png" path="/" encoding="base64">{PNG}</file></questiontext>'),
    q("ddimageortext", "T17 Drag and drop onto image", "<p>Drag the label onto the square.</p>",
      f'<shuffleanswers/><file name="bg.png" path="/" encoding="base64">{PNG}</file>'
      '<drag><no>1</no><text>Square</text><draggroup>1</draggroup></drag>'
      '<drop><text></text><no>1</no><choice>1</choice><xleft>0</xleft><ytop>0</ytop></drop>'),
    q("ddmarker", "T18 Drag markers", "<p>Mark the square.</p>",
      f'<shuffleanswers/><showmisplaced/><file name="bg.png" path="/" encoding="base64">{PNG}</file>'
      '<drag><no>1</no><text>Here</text><noofdrags>1</noofdrags></drag>'
      '<drop><no>1</no><shape>rectangle</shape><coords>0,0;1,1</coords><choice>1</choice></drop>'),
    q("description", "T19 Description (not a question)", "<p>The next questions are about the solar system.</p>", "", "0"),
]

xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<quiz>\n'
       '  <question type="category"><category><text>$course$/top/All question types (automation test)</text></category></question>'
       + "".join(QUESTIONS) + "\n</quiz>\n")
out = Path(__file__).with_name("all-types.xml")
out.write_text(xml, encoding="utf-8")
print(f"{len(QUESTIONS)} questions -> {out}")
