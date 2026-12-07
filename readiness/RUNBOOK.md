# Med paper migration: runbook (for Claude)

David starts a paper by saying: **"Migrate <paper code>"** (for example `Migrate 2027d3_Renal`). Do these steps in order and stop at each **STOP**.

## 0. Set up (each session)
- Start the receiver in the background: `cd readiness && cp wizard/wizard.html data/out/wizard.html && python receiver.py` (long timeout).
- Claude in Chrome: there must be one signed-in tab on https://medschool.otago.ac.nz and one on https://aoroa.otago.ac.nz, each with an RX popup open to localhost:8765. If either is asking for sign-in or MFA, **STOP** and ask David to sign in. Never type his password.
- Load scripts with `{get:'<name>.json'}` and `(0,eval)(JSON.parse(text).src)`. Stage a script first with `json.dumps({'src': open(js).read()})` into `data/out/`.

## 1. Find the paper
- Jira: search LMSUP for the code (`summary ~ "<code>"`). Note the key and the co-ordinators (customfield_10484/10485).
- Aoroa course id: from `data/aoroa_courses.json`. MedMoodle 2026 and 2027 ids: `/course/search.php?search=<name>`.
- Write `data/progress/<code>.json` (copy the shape of `2027d4_Surg.json`).

## 2. Copy and tidy (Aoroa)
- `copy_from_staging.js`: run `plan` first, then `build`, if the 2027 course is still empty.
- The wizard (practice paper 27981, topic 903698) does the tidy: Med unit order, labels as pages, dead links always removed, dated lectures moved into a hidden "2026 Lectures" unit.

## 3. Quizzes (only if MedMoodle 2026 has any; skip names with TEST or DO NOT USE)
- MedMoodle tab: `moodle_quizzes.js`, then `prepareQuiz(c2027, c2026, cmid)` for each quiz.
  - If a 2027 copy already existed, check that it's hidden and its dates have moved on 364 days.
- Aoroa tab: `aoroa_quizzes.js`, then `quizLink(ou, prep)`.
  - Then place each link in Aromatawai | Assessments through the UI: Add, then Add Existing, then External Tool Activity, then search for it.
  - **Never press "+ Grade Item"**: it creates a duplicate grade item at once.
  - Then run `finishQuiz(ou, prep)`. It hides the link, sets its dates and attaches the grade item. It is safe to re-run.
- Never convert question types. Never copy out or reveal passwords.

## 4. Essentials
- `addEchoVideo(ou)`. eReserve is an LTI Advantage link: place it through the UI only if Moodle 2026 had a visible readings tool.

## 5. Check
- `validate_collect.js`: run `collectMoodle(code, c2026, c2027)` and `collectAoroa(code, ou)`.
- Then run `python validate.py <code>`, `python md2docx.py data/validation/<code>.md`, and `python dashboard_data.py`.
- Fix every FAIL you can, re-run the check, and list every HAND for David.

## 6. Report: STOP before anything outward
- Show David the summary: passes, fixes, open items.
- Ask before you:
  - post the Jira progress comment (none until his UAT has passed);
  - upload the report to Google Drive;
  - replace the dashboard data (artifact d24207c9-6261-4e3f-a88e-15ac2e01485f);
  - delete anything.
- Never restart the PC. Never push to main.
