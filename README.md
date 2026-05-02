# CIPHER

Safe. Thoughts first. No fluff.

## What is CIPHER?

A minimalist encrypted messaging app for meaningful human connection. No algorithms. No feed drama. Just signal.

- **Discovery Feed:** Browse vibes. Message people who complement you.
- **Anonymous Chat:** 1-hour encrypted chats with strangers. If you click, connect.
- **Direct Chat:** Ongoing encrypted conversations.

## Tech Stack

- Frontend: HTML/CSS/Vanilla JS (single-page app)
- Backend: Python + FastAPI
- Database: SQLite3
- Security: TweetNaCl (client-side E2EE)
- Real-time: WebSockets

## Run Locally

```bash
pip install -r requirements.txt
uvicorn server:app --reload
# Visit http://localhost:8000
```

Or with Docker:

```bash
docker-compose up
```

## Deploy

Push to `main` → GitHub Actions runs tests → deploys to DigitalOcean App Platform.

Set `DIGITALOCEAN_ACCESS_TOKEN` in GitHub repository secrets.

## Rules

- No numbers in messages
- No links in messages
- No social media handles
- No profile photos (pixel avatars only)
- Anonymous chats expire in 1 hour
- Your real name is only shown inside chats, never in the feed
