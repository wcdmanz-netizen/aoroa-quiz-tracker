# Brightspace-native question types: what we tested (otagotest, 7 Dec 2026)

Common Cartridge only carries multiple choice, multi-select, true/false, short answer (fib) and essay.
Brightspace's course import **silently drops** everything else from a CC package, whatever metadata is
added (12 probe encodings tried, `probe_types.py`). The question-library "Upload a File" route finds
nothing in a CC package either.

Brightspace's **own** package format does carry the rest. We built one of each type by hand in paper
25921, exported it ("Export as Brightspace Package"), and copied the markup into `d2l_items.py`.

## Package layout

```
imsmanifest.xml            <resource type="webcontent" d2l_2p0:material_type="d2lquiz" href="quiz_d2l_1.xml"/>
                           (or material_type="d2lquestionlibrary" href="questiondb.xml" for the library)
quiz_d2l_1.xml             <questestinterop><assessment ...><section ident="CONTAINER_SECTION"> items </section>
questiondb.xml             <questestinterop><objectbank><section title="..."> items </section>
```

Imported with the same course-import API as the CC packages (`POST /d2l/api/le/1.100/import/{ou}/imports/`).

## Item markup (key `qmd_questiontype` values)

| Moodle | Brightspace | QuestionTypeId | Notes |
|---|---|---|---|
| matching | `Matching` | 5 | one `response_grp` per left item; choice and match idents numbered from one sequence |
| ordering | `Ordering` | 6 | `response_grp rcardinality="Ordered"`, `varequal respident=<item>` = position |
| (not used: see below) | `Fill in the Blanks` | 3 | text `material` and `response_str` blanks interleaved in one `flow` |
| calculated | `Arithmetic` | 12 | `mat_extension` holds `<variable>`s and `<formula>`; `{a}` syntax is the same as Moodle |
| (none yet) | `Multi-Short Answer` | 14 | `render_fib d2l_2p0:input_boxes="N"`, one `setvar` per accepted answer |

## What the converter does with them (decided 7 Dec 2026)

The Medical School decided migrated questions must not change type: a different type assesses something
different. So `d2l_items.py` only brings across like-for-like questions and lists the rest for review:

* **Kept:** matching without extra wrong answers, ordering, and calculated questions that pass the checks.
* **Left out for review:** drag and drop into text, select missing words, cloze, calculated multichoice,
  matching with extra wrong answers. Fill in the blanks would make students type what they chose or
  dragged in Moodle, so it isn't used. (It was tested and marks correctly; the markup is in git history.)
* **Calculated checks.** Aoroa draws new random values in min..max at each attempt; Moodle uses a stored
  list. A question is kept only if it has one answer at 100%, private uniform datasets, no units, decimal-
  place (not sig-fig) marking, relative or nominal tolerance, a formula of plain `+ - * / ( )` over defined
  variables that works across the whole range (ends, zero and 50 random draws), and no stored values that
  were hand-edited outside the range or its decimals. `tests/test_d2l_rules.py` covers each rule.

## Findings that matter

* **Fill in the blanks weights are a share of the whole question.** Two blanks at 100% each scored 200%.
  Each blank's answers are scaled so the blanks add up to 100% (cloze parts keep their Moodle weights).
* **Matching distractors break the import.** A match that no choice points to (Moodle's extra wrong
  answer) makes Brightspace drop the whole question without an error. Such questions are left out for review.
* Our own idents (`QUES_M2A_n`) are fine; `qmd_globalid` / `d2l_2p0:id` are not needed.
* The quiz imports hidden (`is_active no`), one attempt.

## Marking check (preview attempts in quiz 19950)

Answers: matching 1 of 3 right, ordering right, drag-into-text right, select-missing-words 1 of 2 right,
cloze right, arithmetic right. Expected 1 + 4 + 2 + 1 + 3 + 1 = **12 / 15**. Brightspace scored **12**.
