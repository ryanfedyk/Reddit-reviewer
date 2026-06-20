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
run.py                 # launches uvicorn (local)
Dockerfile             # Cloud Run container
firebase.json          # Hosting -> Cloud Run rewrites + Firestore rules
firestore.rules        # deny direct client access (backend uses Admin SDK)
app/
  config.py            # env/.env settings + deployment toggles
  storage/             # pluggable persistence
    __init__.py        #   dispatcher (sqlite | firestore)
    sqlite_backend.py  #   local SQLite (data/reviewer.db)
    firestore_backend.py  # Firestore (Cloud Run)
  firebase_app.py      # lazy Firebase Admin init (auth + Firestore)
  auth.py              # Firebase ID-token + scan-token gates
  reddit_client.py     # PRAW: discover items + post replies
  drafter.py           # Gemini draft generation
  notifier.py          # SMTP email notifications
  scanner.py           # discover -> draft -> store -> notify
  main.py              # FastAPI app: scan loop + REST API + UI + cron endpoint
  static/              # browser UI (vanilla HTML/CSS/JS + Firebase Auth)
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
| POST | `/api/scan` | run a scan immediately (signed-in user) |
| POST | `/api/cron/scan` | scheduled scan (Cloud Scheduler, `X-Scan-Token`) |
| GET  | `/api/web-config` | public: auth flag + Firebase web config |

## Deploying to Firebase (Cloud Run + Hosting + Auth)

The app runs locally as-is (SQLite, no login, in-process scan loop). For a
hosted deploy it flips three things via env vars — all set for you in the
`Dockerfile`:

| Concern | Local | Firebase / Cloud Run |
| ------- | ----- | -------------------- |
| Storage | SQLite file | Firestore (`STORAGE_BACKEND=firestore`) |
| Scanning | in-process loop | Cloud Scheduler → `/api/cron/scan` (`BACKGROUND_SCAN=false`) |
| Access | open | Firebase Auth, Google login (`AUTH_ENABLED=true`) |

### One-time setup

1. **Create a Firebase project** (it's also a GCP project) and enable:
   - **Authentication** → Sign-in method → **Google**.
   - **Firestore** (Native mode).
2. **Register a Web App** in Firebase console → Project settings → copy the
   `apiKey`, `authDomain`, `projectId`.
3. Install the [Firebase CLI](https://firebase.google.com/docs/cli) and
   `gcloud`, then `firebase login` / `gcloud auth login`.
4. Put your real project id in `.firebaserc` (replace `YOUR_FIREBASE_PROJECT_ID`).

### Store secrets in Secret Manager

```bash
PROJECT=your-project-id
for s in REDDIT_CLIENT_ID REDDIT_CLIENT_SECRET REDDIT_USERNAME \
         REDDIT_PASSWORD GEMINI_API_KEY SCAN_TOKEN \
         SMTP_HOST SMTP_USER SMTP_PASSWORD; do
  printf "value-for-$s" | gcloud secrets create $s --data-file=- --project $PROJECT \
    || printf "value-for-$s" | gcloud secrets versions add $s --data-file=- --project $PROJECT
done
```

`SCAN_TOKEN` is any long random string — Cloud Scheduler sends it to prove a
scan request is legitimate.

### Deploy the container to Cloud Run

```bash
gcloud run deploy reddit-reviewer \
  --source . --region us-central1 --allow-unauthenticated --project $PROJECT \
  --set-env-vars AUTH_ENABLED=true,STORAGE_BACKEND=firestore,BACKGROUND_SCAN=false \
  --set-env-vars ALLOWED_EMAILS=you@gmail.com \
  --set-env-vars FIREBASE_PROJECT_ID=$PROJECT,FIREBASE_API_KEY=xxx,FIREBASE_AUTH_DOMAIN=$PROJECT.firebaseapp.com \
  --set-env-vars APP_BASE_URL=https://your-hosting-domain \
  --set-secrets REDDIT_CLIENT_ID=REDDIT_CLIENT_ID:latest,REDDIT_CLIENT_SECRET=REDDIT_CLIENT_SECRET:latest,REDDIT_USERNAME=REDDIT_USERNAME:latest,REDDIT_PASSWORD=REDDIT_PASSWORD:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest,SCAN_TOKEN=SCAN_TOKEN:latest,SMTP_HOST=SMTP_HOST:latest,SMTP_USER=SMTP_USER:latest,SMTP_PASSWORD=SMTP_PASSWORD:latest
```

`--allow-unauthenticated` is safe here because the app enforces Firebase Auth
itself; the cron endpoint is protected by `SCAN_TOKEN`.

### Put Firebase Hosting in front

```bash
firebase deploy --only hosting,firestore:rules --project $PROJECT
```

`firebase.json` rewrites all traffic to the Cloud Run service and serves the
reserved `/__/firebase/*` auth helpers. Your app is now at
`https://<project>.web.app`.

### Schedule the scans

```bash
gcloud scheduler jobs create http reddit-reviewer-scan \
  --schedule "*/15 * * * *" --uri "$(gcloud run services describe reddit-reviewer \
      --region us-central1 --format 'value(status.url)')/api/cron/scan" \
  --http-method POST --headers "X-Scan-Token=your-scan-token" \
  --location us-central1 --project $PROJECT
```

That's it: Cloud Scheduler triggers a scan every 15 minutes, drafts land in
Firestore, you get an email, and you review/post from the Hosting URL after
signing in with Google.

> Add your Hosting domain (`<project>.web.app`) to Firebase Auth → Settings →
> **Authorized domains** so Google sign-in works.

## Notes & safety

- Credentials and the SQLite database live locally and are git-ignored.
- Keep the server bound to `127.0.0.1` (the default) unless you add auth — the
  API can post to Reddit on your behalf.
- Respect each subreddit's rules on automated/AI-assisted participation. This
  tool keeps a human in the loop by design; use it that way.
```
