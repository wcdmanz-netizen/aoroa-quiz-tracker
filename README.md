# Quiz migration tracker

A small app for tracking the move of Moodle quizzes into Aoroa (Brightspace): a tick-off
screen for the team, and **The Crossing**, a 3D view where each quiz is a stone crossing a
river from Moodle to Aoroa.

- `app.py`: FastAPI app and JSON API (Postgres in production, SQLite locally)
- `static/`: the tick-off screen, The Crossing, the login screen and the 3D library
- `seed/quizzes.enc`: the quiz list, **encrypted**. It's loaded into the database on first
  start, using `SEED_KEY`. Without that key the file can't be read.

## Settings (environment variables)

| Name | What |
|---|---|
| `DATABASE_URL` | Postgres connection string |
| `TEAM_CODE` | The code people type to get in |
| `SEED_KEY` | Decrypts `seed/quizzes.enc` |

## Run locally

```
pip install -r requirements.txt
DATABASE_URL=sqlite:///tracker.db TEAM_CODE=test SEED_KEY=... uvicorn app:app --reload
```

## The Track (/track)

A walk from today (trailhead) to the end of 2027 (summit). Each paper is a campsite at the date its first quiz
is needed: the tent is coloured by the paper's status in Jira, the cairn has one stone per quiz coloured by its
status in this tracker. Huts are deadlines. Papers with no need-by date sit in the Fog Flats.

## Jira (read-only)

Paper status comes from LMSUP issues labelled MedMoodle. The app only ever sends GET requests to Jira.
Until a key is set it shows an encrypted snapshot (`seed/jira_snapshot.enc`). To make it live, set
`JIRA_EMAIL` and `JIRA_TOKEN` (a read-only API token) in Render; it then refreshes at most every 15 minutes.
`JIRA_JQL` overrides the search. Matching rules live in `jira_sync.py`.

## Aoroa check (what already exists in Aoroa)

`/aoroa-check.html` downloads a page to upload to a sandbox course in Aoroa. Opened there, it runs in the
viewer's own Brightspace session and makes GET calls only: it finds the 2027 offerings for the tracker's
papers, lists their quizzes (and question counts), then sends that list to `/api/aoroa` with the team code.
Matched quizzes move forward only (Not started -> Being moved if empty, otherwise Checking or Done).
Cross-site calls are allowed from `AOROA_ORIGIN` (default https://aoroa.otago.ac.nz) to `/api/aoroa` only.
If Aoroa blocks the call, download the CSV and upload it in the tracker's "Check against Aoroa" panel.
