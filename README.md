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
