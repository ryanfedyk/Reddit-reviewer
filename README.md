# Reddit Reviewer

A local web app that scans your Reddit account, finds comments worth replying
to, drafts a response with **Google Gemini**, emails you when drafts are ready,
and lets you **review, edit, and post** each reply directly from the app.

## What it does

- **Scans on a schedule** (default every 15 min) and on demand ("Scan now").
- **Finds candidates** from:
  - replies to your comments and posts (your inbox),
  - username mentions (`u/you`),
  - keyword matches in subreddits you choose (proactive engagement),
  - optionally filtered to threads you **haven't already replied to**.
- **Drafts a reply** for each item using Gemini, steered by your own style guidance.
- **Emails you** a summary with a link back to the app when new drafts land.
- **Review UI**: edit the draft, regenerate it, post it to Reddit, or dismiss it.

Nothing is ever posted automatically — you click **Post to Reddit** on each one.

## Architecture

```
run.py                 # launches uvicorn
app/
  config.py            # env/.env settings
  db.py                # SQLite storage (data/reviewer.db)
  reddit_client.py     # PRAW: discover items + post replies
  drafter.py           # Gemini draft generation
  notifier.py          # SMTP email notifications
  scanner.py           # discover -> draft -> store -> notify
  main.py              # FastAPI app: background scan loop + REST API + UI
  static/              # browser UI (vanilla HTML/CSS/JS)
```

## Setup

### 1. Install dependencies

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Create a Reddit "script" app

1. Go to <https://www.reddit.com/prefs/apps> → **create another app**.
2. Choose type **script**.
3. Set the redirect URI to `http://localhost:8000` (unused, but required).
4. Note the **client id** (under the app name) and **client secret**.

> Note: script apps require a Reddit account **without** 2FA, or an app
> password. The account that owns the script app is the one that will post.

### 3. Get a Gemini API key

Create a key at <https://aistudio.google.com/apikey>.

### 4. Configure

```bash
cp .env.example .env
# then edit .env and fill in the values
```

At minimum set the `REDDIT_*` values and `GEMINI_API_KEY`. To enable keyword
monitoring, set `KEYWORD_SUBREDDITS` and `KEYWORDS`. To enable email
notifications, set the `SMTP_*` / `EMAIL_*` values (for Gmail, use an
[app password](https://support.google.com/accounts/answer/185833)).

### 5. Run

```bash
python run.py
```

Open <http://127.0.0.1:8000>. Click **Scan now** to pull in drafts immediately,
or wait for the scheduled scan.

## How drafting is steered

Set `DRAFT_STYLE` in `.env` to describe your voice and any rules (length, tone,
things to avoid). The model is also told never to fabricate facts or personal
experiences you haven't shared, and to ask a clarifying question when unsure.

## API (for reference)

| Method | Path | Purpose |
| ------ | ---- | ------- |
| GET  | `/api/status` | config + auth + counts |
| GET  | `/api/drafts?status=pending` | list items (`pending`/`posted`/`dismissed`/`all`) |
| PUT  | `/api/drafts/{id}` | save an edited draft |
| POST | `/api/drafts/{id}/regenerate` | regenerate the draft |
| POST | `/api/drafts/{id}/post` | post the reply to Reddit |
| POST | `/api/drafts/{id}/dismiss` | dismiss the item |
| POST | `/api/scan` | run a scan immediately |

## Notes & safety

- Credentials and the SQLite database live locally and are git-ignored.
- Keep the server bound to `127.0.0.1` (the default) unless you add auth — the
  API can post to Reddit on your behalf.
- Respect each subreddit's rules on automated/AI-assisted participation. This
  tool keeps a human in the loop by design; use it that way.
```
