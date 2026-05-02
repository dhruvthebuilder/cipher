Build CIPHER from scratch. Delete everything in the current repo and start fresh. Deploy to GitHub under `dhruvthebuilder/cipher`. This must be production-ready and deployable in ONE session — no follow-ups, no "we'll add this later." Everything ships now.

---

## WHAT CIPHER IS

A minimalist encrypted messaging app. Two modes:

1. **General Mode (Discovery Feed):** Browse users by vibe. No real names shown — only pixelated avatars and usernames. Real name revealed ONLY inside chat windows.
2. **Anonymous Mode:** System matches you with a complementary stranger for a 1-hour encrypted text chat. If both want to continue, convert to direct chat.

**Tagline:** Safe. Thoughts first. No fluff.

---

## TECH STACK

- **Frontend:** HTML, CSS, Vanilla JS (single-page app, no frameworks)
- **Backend:** Python + FastAPI
- **Database:** SQLite3 (local dev) — structured for easy PostgreSQL migration later
- **Security:** TweetNaCl (client-side E2EE)
- **Deployment:** DigitalOcean App Platform via GitHub Actions CI/CD

---

## DESIGN SYSTEM (Match the Figma screens I'm sharing)

### Visual Language
- **Background:** `#0a0a0a` (pixel black)
- **Cards/Surfaces:** `#1a1a1a`
- **Borders:** `1px solid #333333`
- **Primary Text:** `#ffffff`
- **Muted Text:** `#888888`
- **Accent (green for actions):** `#4ade80`
- **Error/Timer:** `#ff6b6b`
- **Font:** `'Courier New', monospace` throughout — all labels uppercase, letter-spacing 1px
- **Border Radius:** 2px max (sharp, retro)
- **Spacing rhythm:** 8px / 12px / 16px / 24px

### Chat Windows
- **Must look like WhatsApp** — message bubbles, left/right alignment, timestamps, scroll behavior
- Sent messages: right-aligned, slightly lighter background (`#333`)
- Received messages: left-aligned, darker background (`#1a1a1a`)
- No read receipts. No typing indicators. Just messages and timestamps.
- Input bar pinned to bottom with text field + send button

### Avatars
- **10 pixelated avatar options** — generate these as simple 32x32 pixel art SVGs:
  1. Skull
  2. Ghost
  3. Robot
  4. Cat
  5. Alien
  6. Moon
  7. Lightning bolt
  8. Diamond
  9. Eye
  10. Flame
- Users select one during signup. Displayed in feed cards and chat headers.
- NO profile photo uploads. Ever.

### Username Rules
- Must be 3-20 characters
- Only lowercase letters, numbers, underscores
- Encourage interesting names — placeholder text: "choose something memorable"
- Username shown in discovery feed
- **Real name** is a separate field, only revealed inside chat windows (not in feed)

---

## DATABASE SCHEMA

```sql
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    vibe TEXT NOT NULL,
    vibe_type TEXT NOT NULL CHECK(vibe_type IN ('introvert', 'extrovert', 'ambivert')),
    avatar_id INTEGER NOT NULL CHECK(avatar_id BETWEEN 1 AND 10),
    public_key TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE anon_sessions (
    id TEXT PRIMARY KEY,
    user1_id TEXT NOT NULL,
    user2_id TEXT NOT NULL,
    started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL,
    active BOOLEAN DEFAULT 1,
    converted_to_direct BOOLEAN DEFAULT 0,
    FOREIGN KEY(user1_id) REFERENCES users(id),
    FOREIGN KEY(user2_id) REFERENCES users(id)
);

CREATE TABLE direct_chats (
    id TEXT PRIMARY KEY,
    user1_id TEXT NOT NULL,
    user2_id TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user1_id) REFERENCES users(id),
    FOREIGN KEY(user2_id) REFERENCES users(id),
    UNIQUE(user1_id, user2_id)
);

CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    chat_type TEXT NOT NULL CHECK(chat_type IN ('anon', 'direct')),
    sender_id TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(sender_id) REFERENCES users(id)
);

CREATE TABLE anon_queue (
    id TEXT PRIMARY KEY,
    user_id TEXT UNIQUE NOT NULL,
    vibe_type TEXT NOT NULL,
    joined_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id)
);
```

---

## API ENDPOINTS

### Auth
- `POST /auth/signup` — Create user (username, display_name, vibe, avatar_id, public_key). Returns user object + token.
- `POST /auth/login` — Login with username. Returns user object + token.

### Feed
- `GET /feed?user_id={id}&page={n}` — Paginated feed of complementary-vibe users. Returns: username, vibe, vibe_type, avatar_id. Does NOT return display_name.

### Anonymous Chat
- `POST /anon/join-queue` — Add user to matching queue.
- `GET /anon/check-match?user_id={id}` — Poll for match. Returns match info or "waiting".
- `POST /anon/{session_id}/end` — End session early.
- `POST /anon/{session_id}/convert` — Both users agree → creates direct chat.

### Direct Chat
- `POST /direct/create` — Create direct chat between two users.
- `GET /direct/list?user_id={id}` — List all direct chats for user.

### Messages (shared for both chat types)
- `POST /chat/{chat_id}/send` — Send text message. Validates: no numbers, no URLs, max 500 chars.
- `GET /chat/{chat_id}/messages?limit=50` — Get messages (paginated, chronological).

### User
- `GET /user/{user_id}` — Full profile (includes display_name — only called inside chat views).
- `PUT /user/{user_id}/vibe` — Update vibe text.

---

## MATCHING ALGORITHM (Anonymous Mode)

This is the core differentiator. Build this carefully:

```python
# Matching logic for anonymous chat

INTROVERT_MARKERS = [
    "quiet", "chill", "introspective", "solo", "books", "thinking",
    "calm", "reflective", "depth", "minimal", "cozy", "peace",
    "listen", "observe", "private", "philosophical", "deep",
    "introverted", "writing", "music", "art", "solitude"
]

EXTROVERT_MARKERS = [
    "social", "energy", "adventure", "outgoing", "people", "talk",
    "vibrant", "spontaneous", "meet", "explore", "loud", "fun",
    "party", "group", "active", "dynamic", "passionate",
    "extroverted", "travel", "sports", "dancing", "networking"
]

def compute_vibe_score(vibe_text: str) -> dict:
    """Score a vibe across multiple dimensions."""
    words = vibe_text.lower().split()
    
    introvert_hits = sum(1 for w in words if w in INTROVERT_MARKERS)
    extrovert_hits = sum(1 for w in words if w in EXTROVERT_MARKERS)
    
    # Normalize to 0-1 scale
    total = max(introvert_hits + extrovert_hits, 1)
    
    return {
        "introvert_score": introvert_hits / total,
        "extrovert_score": extrovert_hits / total,
        "vibe_length": len(vibe_text),
        "word_count": len(words)
    }

def match_users(user_a_vibe: str, user_b_vibe: str) -> float:
    """
    Compute compatibility score between two users.
    Higher score = better match.
    
    Rules:
    - Opposite vibe types score highest (introvert + extrovert = ideal)
    - Similar vibe lengths suggest similar effort/investment
    - Some randomness to prevent deterministic matching
    """
    score_a = compute_vibe_score(user_a_vibe)
    score_b = compute_vibe_score(user_b_vibe)
    
    # Opposite attraction: difference in introvert/extrovert scores
    polarity = abs(score_a["introvert_score"] - score_b["introvert_score"])
    
    # Effort similarity: similar vibe lengths suggest similar investment
    length_ratio = min(score_a["vibe_length"], score_b["vibe_length"]) / max(score_a["vibe_length"], score_b["vibe_length"], 1)
    
    # Weighted score
    compatibility = (polarity * 0.6) + (length_ratio * 0.2) + (random.random() * 0.2)
    
    return compatibility

# Queue-based matching:
# 1. User joins queue
# 2. System finds best match from opposite vibe_type in queue
# 3. If no opposite available, wait (poll every 3 seconds)
# 4. Match found → create anon_session with 1-hour expiry
# 5. Both users enter chat
```

---

## MESSAGE VALIDATION (Server-side, strict)

```python
import re

def validate_message(content: str) -> tuple[bool, str]:
    """
    Restrictive message validation.
    Returns (is_valid, error_reason).
    """
    
    # Empty check
    if not content or not content.strip():
        return False, "message cannot be empty"
    
    # Length check
    if len(content) > 500:
        return False, "message too long (max 500 chars)"
    
    # No digits at all (prevents phone numbers, ages, addresses, card numbers)
    if re.search(r'\d', content):
        return False, "numbers are not allowed in cipher"
    
    # No URLs
    if re.search(r'(https?://|www\.|\.com|\.org|\.net|\.io|\.co)', content, re.IGNORECASE):
        return False, "links are not allowed in cipher"
    
    # No email patterns
    if re.search(r'@\w+\.\w+', content):
        return False, "email addresses are not allowed"
    
    # No social media handles with platform names
    if re.search(r'(instagram|snapchat|telegram|whatsapp|discord|twitter|tiktok|facebook)', content, re.IGNORECASE):
        return False, "social media references are not allowed"
    
    return True, ""
```

---

## FRONTEND STRUCTURE

Single `index.html` file with embedded CSS and JS. Sections:

### Screen 1: Landing / Login
- CIPHER logo (text-based, large monospace)
- "Safe. Thoughts first. No fluff." tagline
- Two buttons: "Create Account" / "Login"
- Dark, minimal, centered

### Screen 2: Signup Flow (multi-step)
- **Step 1:** Username (text input, validation feedback)
- **Step 2:** Display Name (your real name — explain it's only shown in chats)
- **Step 3:** Vibe (textarea, 10-150 chars, real-time counter)
- **Step 4:** Avatar Selection (grid of 10 pixelated SVG options, tap to select)
- **Step 5:** Quick Preview (show how your card looks in the feed)
- Final: "Create" button

### Screen 3: Main App (tabbed)
- **Bottom nav:** Feed | Anonymous | Chats
- Feed tab: scrollable card list (username, vibe, avatar — NO display_name)
  - Each card has "Message" button → opens direct chat
- Anonymous tab: "Find Someone" button → joins queue → shows "searching..." → match found → chat window
- Chats tab: list of active direct chats (partner username + avatar)

### Screen 4: Chat Window (WhatsApp-style)
- Header: avatar + username + display_name (revealed here only)
- For anon chats: header shows "anonymous" + partner's vibe + countdown timer
- Message area: scrollable, bubbles, timestamps
- Input: text field + send button
- For anon chats: "End Chat" and "Connect" buttons in header

### Screen 5: Anonymous Chat Active
- Same as chat window but with:
  - Red countdown timer (e.g., "47m 23s")
  - "End" button (ends chat, returns to anonymous tab)
  - "Connect" button (sends connection request — if both tap, creates direct chat)
  - Partner shown as "anonymous" with their vibe text only

---

## FEATURES EXPLICITLY NOT INCLUDED

- ❌ No groups
- ❌ No voice messages
- ❌ No image/file uploads
- ❌ No friend codes
- ❌ No friends list (replaced by direct chats)
- ❌ No profile photos (pixelated avatars only)
- ❌ No read receipts
- ❌ No typing indicators
- ❌ No push notifications (v2)

---

## CI/CD PIPELINE (GitHub Actions)

Create `.github/workflows/deploy.yml`:

```yaml
name: Deploy CIPHER

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      
      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt
          pip install pytest httpx
      
      - name: Run tests
        run: pytest tests/ -v
      
      - name: Lint
        run: |
          pip install ruff
          ruff check .

  build:
    needs: test
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main'
    steps:
      - uses: actions/checkout@v4
      
      - name: Build Docker image
        run: docker build -t cipher:latest .
      
      - name: Tag and push
        run: |
          echo "Build successful — ready for deployment"

  deploy:
    needs: build
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main'
    steps:
      - uses: actions/checkout@v4
      
      - name: Deploy to DigitalOcean
        uses: digitalocean/app_action@v1.1.5
        with:
          app_name: cipher
          token: ${{ secrets.DIGITALOCEAN_ACCESS_TOKEN }}
```

Also create:

### `Dockerfile`
```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
```

### `requirements.txt`
```
fastapi==0.104.1
uvicorn[standard]==0.24.0
python-multipart==0.0.6
pynacl==1.5.0
```

### `tests/test_api.py`
```python
from fastapi.testclient import TestClient
from server import app

client = TestClient(app)

def test_signup():
    response = client.post("/auth/signup", json={
        "username": "test_user",
        "display_name": "Test Person",
        "vibe": "quiet reader who loves deep conversations",
        "avatar_id": 3,
        "public_key": "test-key-abc"
    })
    assert response.status_code == 200
    data = response.json()
    assert data["username"] == "test_user"
    assert "user_id" in data

def test_signup_duplicate():
    # First signup
    client.post("/auth/signup", json={
        "username": "dupe_test",
        "display_name": "Dupe",
        "vibe": "testing duplicate prevention logic",
        "avatar_id": 1,
        "public_key": "key-1"
    })
    # Duplicate
    response = client.post("/auth/signup", json={
        "username": "dupe_test",
        "display_name": "Dupe Again",
        "vibe": "testing duplicate prevention logic",
        "avatar_id": 2,
        "public_key": "key-2"
    })
    assert response.status_code == 400

def test_message_validation_no_numbers():
    response = client.post("/chat/fake-id/send", json={
        "sender_id": "fake-user",
        "content": "call me at 9876543210",
        "message_type": "text"
    })
    assert response.status_code == 400

def test_message_validation_no_urls():
    response = client.post("/chat/fake-id/send", json={
        "sender_id": "fake-user",
        "content": "check out https://example.com",
        "message_type": "text"
    })
    assert response.status_code == 400

def test_message_validation_no_socials():
    response = client.post("/chat/fake-id/send", json={
        "sender_id": "fake-user",
        "content": "add me on instagram",
        "message_type": "text"
    })
    assert response.status_code == 400

def test_feed_returns_complementary():
    # Create introvert
    r1 = client.post("/auth/signup", json={
        "username": "quiet_soul",
        "display_name": "Quiet One",
        "vibe": "quiet reflective deep thinker who loves books",
        "avatar_id": 5,
        "public_key": "key-intro"
    })
    intro_id = r1.json()["user_id"]
    
    # Create extrovert
    r2 = client.post("/auth/signup", json={
        "username": "party_starter",
        "display_name": "Party Person",
        "vibe": "social energy adventure outgoing people lover",
        "avatar_id": 7,
        "public_key": "key-extro"
    })
    
    # Feed for introvert should show extrovert
    feed = client.get(f"/feed?user_id={intro_id}")
    assert feed.status_code == 200
    users = feed.json()["users"]
    
    # Should find the extrovert
    usernames = [u["username"] for u in users]
    assert "party_starter" in usernames
    
    # Should NOT expose display_name in feed
    for u in users:
        assert "display_name" not in u
```

### `.gitignore`
```
__pycache__/
*.pyc
*.pyo
*.db
.env
venv/
.venv/
*.egg-info/
dist/
build/
.pytest_cache/
```

---

## FILE STRUCTURE

```
cipher/
├── .github/
│   └── workflows/
│       └── deploy.yml
├── client/
│   └── index.html          # Single-file frontend (HTML + CSS + JS)
├── tests/
│   └── test_api.py          # API tests
├── server.py                # FastAPI backend (all endpoints)
├── requirements.txt
├── Dockerfile
├── .gitignore
├── .dockerignore
└── README.md
```

---

## README.md

```markdown
# CIPHER

Safe. Thoughts first. No fluff.

## What is CIPHER?

A minimalist encrypted messaging app for meaningful human connection. No algorithms. No feed drama. Just signal.

- **Discovery Feed:** Browse vibes. Message people who complement you.
- **Anonymous Chat:** 1-hour encrypted chats with strangers. If you click, connect.
- **Direct Chat:** Ongoing encrypted conversations.

## Tech Stack

- Frontend: HTML/CSS/Vanilla JS
- Backend: Python + FastAPI
- Database: SQLite3
- Security: TweetNaCl (E2EE)

## Run Locally

```bash
pip install -r requirements.txt
uvicorn server:app --reload
# Visit http://localhost:8000
```

## Deploy

Push to `main` → GitHub Actions runs tests → deploys to DigitalOcean.

## Rules

- No numbers in messages
- No links in messages
- No social media handles
- No profile photos (pixel avatars only)
- Anonymous chats expire in 1 hour
- Your real name is only shown inside chats
```

---

## CRITICAL INSTRUCTIONS

1. **Build everything in ONE session.** Do not say "we can add this later." Ship it all now.
2. **Frontend must be pixel-perfect to the design system above.** Dark, retro, monospace, sharp.
3. **Chat windows must feel like WhatsApp** — fluid scrolling, bubble layout, timestamps, input bar pinned to bottom.
4. **The 10 pixelated avatars must be inline SVGs** — no external image files. Generate them as simple geometric pixel art.
5. **Message validation must be server-side AND client-side.** Double enforcement.
6. **Anonymous matching uses the queue system** — user joins queue, system finds opposite vibe type, creates 1-hour session.
7. **Feed shows username + vibe + avatar only.** Display name is NEVER shown in the feed. Only revealed inside chat windows.
8. **CI/CD pipeline must be functional** — tests run on every push, deployment triggers on main.
9. **Git repo must be initialized and ready to push to `dhruvthebuilder/cipher`.**
10. **No groups. No voice messages. No image uploads. No friend codes. No friends list.**
11. **FastAPI serves both the API and the static frontend** — single deployment unit.
12. **The app must work immediately after `uvicorn server:app --reload`** — no extra setup steps.

Start building. Ship everything.

---

## WEBSOCKET SPECIFICATION

### Endpoint
```
WS /ws/{user_id}?token={jwt_token}
```
Auth happens via query param on connect (headers unavailable in browser WebSocket API).

### Connection Lifecycle
```
Client → Server: WS connect /ws/{user_id}?token=xxx
Server → Client: {"type": "connected", "user_id": "..."}
[every 30s] Client → Server: {"type": "ping"}
[every 30s] Server → Client: {"type": "pong"}
On disconnect: server removes from connection manager, no error
```

### Event Types (Server → Client)
```json
// New message received
{"type": "message", "chat_id": "...", "chat_type": "direct|anon", "message": {"id": "...", "sender_id": "...", "content": "...", "created_at": "..."}}

// Anon match found
{"type": "match_found", "session_id": "...", "expires_at": "...", "partner_vibe": "..."}

// Anon session expired
{"type": "session_expired", "session_id": "..."}

// Partner sent a connect request
{"type": "connect_request", "session_id": "..."}

// Both agreed — direct chat created
{"type": "connect_accepted", "session_id": "...", "direct_chat_id": "..."}

// Partner ended the anon chat early
{"type": "session_ended", "session_id": "..."}
```

### Event Types (Client → Server)
```json
// Send a message (alternative to REST POST)
{"type": "send_message", "chat_id": "...", "chat_type": "direct|anon", "content": "..."}

// Keepalive
{"type": "ping"}
```

### Server-Side Connection Manager (Python)
```python
from fastapi import WebSocket
from typing import Dict

class ConnectionManager:
    def __init__(self):
        self.active: Dict[str, WebSocket] = {}  # user_id → websocket

    async def connect(self, user_id: str, ws: WebSocket):
        await ws.accept()
        self.active[user_id] = ws

    def disconnect(self, user_id: str):
        self.active.pop(user_id, None)

    async def send(self, user_id: str, data: dict):
        ws = self.active.get(user_id)
        if ws:
            try:
                await ws.send_json(data)
            except Exception:
                self.disconnect(user_id)

    async def broadcast(self, user_ids: list[str], data: dict):
        for uid in user_ids:
            await self.send(uid, data)

manager = ConnectionManager()
```

---

## INLINE SVG AVATARS (all 10, 32×32 pixel art)

Embed these directly in `index.html`. Each is a `<svg>` with `viewBox="0 0 16 16"` scaled up via CSS (`width: 32px; height: 32px`).

```html
<!-- 1: Skull -->
<svg id="avatar-1" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="3" y="1" width="10" height="9" fill="#fff"/>
  <rect x="2" y="4" width="12" height="6" fill="#fff"/>
  <rect x="4" y="10" width="3" height="4" fill="#fff"/>
  <rect x="9" y="10" width="3" height="4" fill="#fff"/>
  <rect x="7" y="10" width="2" height="3" fill="#fff"/>
  <rect x="3" y="4" width="3" height="3" fill="#0a0a0a"/>
  <rect x="10" y="4" width="3" height="3" fill="#0a0a0a"/>
  <rect x="6" y="7" width="4" height="2" fill="#0a0a0a"/>
</svg>

<!-- 2: Ghost -->
<svg id="avatar-2" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="4" y="2" width="8" height="10" fill="#fff"/>
  <rect x="3" y="4" width="10" height="8" fill="#fff"/>
  <rect x="3" y="12" width="2" height="2" fill="#fff"/>
  <rect x="7" y="12" width="2" height="2" fill="#fff"/>
  <rect x="11" y="12" width="2" height="2" fill="#fff"/>
  <rect x="5" y="6" width="2" height="2" fill="#0a0a0a"/>
  <rect x="9" y="6" width="2" height="2" fill="#0a0a0a"/>
  <rect x="6" y="9" width="4" height="1" fill="#0a0a0a"/>
</svg>

<!-- 3: Robot -->
<svg id="avatar-3" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="3" y="3" width="10" height="9" fill="#888"/>
  <rect x="2" y="5" width="1" height="3" fill="#888"/>
  <rect x="13" y="5" width="1" height="3" fill="#888"/>
  <rect x="6" y="1" width="4" height="2" fill="#888"/>
  <rect x="7" y="0" width="2" height="1" fill="#4ade80"/>
  <rect x="4" y="5" width="3" height="2" fill="#4ade80"/>
  <rect x="9" y="5" width="3" height="2" fill="#4ade80"/>
  <rect x="5" y="8" width="6" height="1" fill="#0a0a0a"/>
  <rect x="6" y="9" width="1" height="1" fill="#0a0a0a"/>
  <rect x="9" y="9" width="1" height="1" fill="#0a0a0a"/>
  <rect x="4" y="12" width="3" height="3" fill="#888"/>
  <rect x="9" y="12" width="3" height="3" fill="#888"/>
</svg>

<!-- 4: Cat -->
<svg id="avatar-4" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="2" y="1" width="3" height="4" fill="#fff"/>
  <rect x="11" y="1" width="3" height="4" fill="#fff"/>
  <rect x="3" y="4" width="10" height="8" fill="#fff"/>
  <rect x="2" y="5" width="12" height="6" fill="#fff"/>
  <rect x="5" y="6" width="2" height="2" fill="#0a0a0a"/>
  <rect x="9" y="6" width="2" height="2" fill="#0a0a0a"/>
  <rect x="7" y="9" width="2" height="1" fill="#ff6b6b"/>
  <rect x="4" y="9" width="2" height="1" fill="#0a0a0a"/>
  <rect x="10" y="9" width="2" height="1" fill="#0a0a0a"/>
</svg>

<!-- 5: Alien -->
<svg id="avatar-5" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="4" y="1" width="8" height="10" fill="#4ade80"/>
  <rect x="3" y="3" width="10" height="7" fill="#4ade80"/>
  <rect x="4" y="5" width="3" height="3" fill="#0a0a0a"/>
  <rect x="9" y="5" width="3" height="3" fill="#0a0a0a"/>
  <rect x="5" y="6" width="2" height="2" fill="#fff"/>
  <rect x="10" y="6" width="2" height="2" fill="#fff"/>
  <rect x="6" y="9" width="4" height="1" fill="#0a0a0a"/>
  <rect x="1" y="4" width="2" height="1" fill="#4ade80"/>
  <rect x="13" y="4" width="2" height="1" fill="#4ade80"/>
  <rect x="5" y="11" width="2" height="4" fill="#4ade80"/>
  <rect x="9" y="11" width="2" height="4" fill="#4ade80"/>
</svg>

<!-- 6: Moon -->
<svg id="avatar-6" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="5" y="1" width="6" height="2" fill="#fff"/>
  <rect x="3" y="3" width="4" height="2" fill="#fff"/>
  <rect x="2" y="5" width="3" height="6" fill="#fff"/>
  <rect x="3" y="11" width="4" height="2" fill="#fff"/>
  <rect x="5" y="13" width="6" height="2" fill="#fff"/>
  <rect x="11" y="11" width="3" height="2" fill="#fff"/>
  <rect x="12" y="5" width="2" height="6" fill="#fff"/>
  <rect x="11" y="3" width="3" height="2" fill="#fff"/>
  <rect x="7" y="3" width="5" height="10" fill="#0a0a0a"/>
  <rect x="9" y="2" width="3" height="2" fill="#0a0a0a"/>
  <rect x="9" y="12" width="3" height="2" fill="#0a0a0a"/>
</svg>

<!-- 7: Lightning bolt -->
<svg id="avatar-7" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="8" y="1" width="4" height="1" fill="#4ade80"/>
  <rect x="7" y="2" width="4" height="1" fill="#4ade80"/>
  <rect x="6" y="3" width="4" height="1" fill="#4ade80"/>
  <rect x="5" y="4" width="4" height="1" fill="#4ade80"/>
  <rect x="4" y="5" width="7" height="1" fill="#4ade80"/>
  <rect x="5" y="6" width="6" height="1" fill="#4ade80"/>
  <rect x="6" y="7" width="4" height="1" fill="#4ade80"/>
  <rect x="7" y="8" width="3" height="1" fill="#4ade80"/>
  <rect x="7" y="9" width="3" height="1" fill="#4ade80"/>
  <rect x="8" y="10" width="2" height="1" fill="#4ade80"/>
  <rect x="8" y="11" width="2" height="1" fill="#4ade80"/>
  <rect x="8" y="12" width="1" height="2" fill="#4ade80"/>
</svg>

<!-- 8: Diamond -->
<svg id="avatar-8" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="6" y="1" width="4" height="1" fill="#fff"/>
  <rect x="4" y="2" width="8" height="1" fill="#fff"/>
  <rect x="3" y="3" width="10" height="1" fill="#fff"/>
  <rect x="2" y="4" width="12" height="1" fill="#fff"/>
  <rect x="3" y="5" width="10" height="1" fill="#fff"/>
  <rect x="4" y="6" width="8" height="1" fill="#fff"/>
  <rect x="5" y="7" width="6" height="1" fill="#fff"/>
  <rect x="6" y="8" width="4" height="1" fill="#fff"/>
  <rect x="7" y="9" width="2" height="1" fill="#fff"/>
  <rect x="8" y="10" width="1" height="1" fill="#fff"/>
  <rect x="5" y="3" width="2" height="2" fill="#888"/>
  <rect x="8" y="3" width="3" height="1" fill="#ccc"/>
</svg>

<!-- 9: Eye -->
<svg id="avatar-9" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="3" y="6" width="10" height="4" fill="#fff"/>
  <rect x="2" y="7" width="12" height="2" fill="#fff"/>
  <rect x="5" y="5" width="6" height="6" fill="#fff"/>
  <rect x="6" y="6" width="4" height="4" fill="#4ade80"/>
  <rect x="7" y="7" width="2" height="2" fill="#0a0a0a"/>
  <rect x="7" y="7" width="1" height="1" fill="#fff"/>
</svg>

<!-- 10: Flame -->
<svg id="avatar-10" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect x="7" y="1" width="2" height="2" fill="#ff6b6b"/>
  <rect x="6" y="3" width="4" height="2" fill="#ff6b6b"/>
  <rect x="5" y="2" width="2" height="3" fill="#ff6b6b"/>
  <rect x="9" y="2" width="2" height="2" fill="#ff6b6b"/>
  <rect x="4" y="5" width="8" height="4" fill="#ff6b6b"/>
  <rect x="3" y="7" width="10" height="4" fill="#ff6b6b"/>
  <rect x="4" y="11" width="8" height="2" fill="#ff6b6b"/>
  <rect x="5" y="13" width="6" height="2" fill="#ff6b6b"/>
  <rect x="6" y="4" width="2" height="4" fill="#fff"/>
  <rect x="7" y="3" width="1" height="5" fill="#fff"/>
</svg>
```

---

## JWT AUTH SPECIFICATION

### Token Structure
```json
{
  "user_id": "uuid-string",
  "username": "lowercase_handle",
  "exp": 1234567890
}
```

### Configuration
- Secret key: `CIPHER_SECRET_KEY` env var (required, no default)
- Expiry: 7 days (no refresh tokens — simplicity wins)
- Algorithm: HS256
- Header: `Authorization: Bearer <token>`

### Python helpers
```python
import jwt, os
from datetime import datetime, timedelta
from fastapi import HTTPException, Header

SECRET = os.environ["CIPHER_SECRET_KEY"]

def create_token(user_id: str, username: str) -> str:
    payload = {
        "user_id": user_id,
        "username": username,
        "exp": datetime.utcnow() + timedelta(days=7)
    }
    return jwt.encode(payload, SECRET, algorithm="HS256")

def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "invalid token")

def require_auth(authorization: str = Header(...)) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    return decode_token(authorization[7:])
```

### Endpoint Auth Requirements
| Endpoint | Auth Required |
|---|---|
| `POST /auth/signup` | No |
| `POST /auth/login` | No |
| `GET /feed` | Yes |
| `POST /anon/join-queue` | Yes |
| `GET /anon/check-match` | Yes |
| `POST /anon/{id}/end` | Yes |
| `POST /anon/{id}/convert` | Yes |
| `POST /direct/create` | Yes |
| `GET /direct/list` | Yes |
| `POST /chat/{id}/send` | Yes |
| `GET /chat/{id}/messages` | Yes |
| `GET /user/{id}` | Yes |
| `PUT /user/{id}/vibe` | Yes |
| `WS /ws/{user_id}` | Yes (query param) |

---

## COMPLETE server.py SKELETON

```python
import os, re, uuid, random, sqlite3
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from typing import Optional

import jwt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

# --- Config ---
SECRET = os.environ.get("CIPHER_SECRET_KEY", "dev-secret-change-in-prod")
DB_PATH = os.environ.get("DATABASE_URL", "cipher.db")
ANON_SESSION_MINUTES = int(os.environ.get("ANON_SESSION_DURATION_MINUTES", "60"))

# --- DB ---
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
            display_name TEXT NOT NULL, vibe TEXT NOT NULL,
            vibe_type TEXT NOT NULL, avatar_id INTEGER NOT NULL,
            public_key TEXT NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS anon_sessions (
            id TEXT PRIMARY KEY, user1_id TEXT NOT NULL, user2_id TEXT NOT NULL,
            started_at DATETIME DEFAULT CURRENT_TIMESTAMP, expires_at DATETIME NOT NULL,
            active BOOLEAN DEFAULT 1, converted_to_direct BOOLEAN DEFAULT 0,
            connect_request_from TEXT,
            FOREIGN KEY(user1_id) REFERENCES users(id),
            FOREIGN KEY(user2_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS direct_chats (
            id TEXT PRIMARY KEY, user1_id TEXT NOT NULL, user2_id TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user1_id) REFERENCES users(id),
            FOREIGN KEY(user2_id) REFERENCES users(id),
            UNIQUE(user1_id, user2_id)
        );
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY, chat_id TEXT NOT NULL,
            chat_type TEXT NOT NULL, sender_id TEXT NOT NULL,
            content TEXT NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(sender_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS anon_queue (
            id TEXT PRIMARY KEY, user_id TEXT UNIQUE NOT NULL,
            vibe_type TEXT NOT NULL, joined_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
    """)
    conn.commit()
    conn.close()

# --- WebSocket manager ---
class ConnectionManager:
    def __init__(self):
        self.active: dict[str, WebSocket] = {}
    async def connect(self, user_id: str, ws: WebSocket):
        await ws.accept()
        self.active[user_id] = ws
    def disconnect(self, user_id: str):
        self.active.pop(user_id, None)
    async def send(self, user_id: str, data: dict):
        ws = self.active.get(user_id)
        if ws:
            try:
                await ws.send_json(data)
            except Exception:
                self.disconnect(user_id)
    async def broadcast(self, user_ids: list[str], data: dict):
        for uid in user_ids:
            await self.send(uid, data)

manager = ConnectionManager()

# --- App ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="CIPHER", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# --- Auth helpers ---
def create_token(user_id: str, username: str) -> str:
    payload = {"user_id": user_id, "username": username,
               "exp": datetime.utcnow() + timedelta(days=7)}
    return jwt.encode(payload, SECRET, algorithm="HS256")

def require_auth(authorization: str = Header(...)) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    try:
        return jwt.decode(authorization[7:], SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "invalid token")

# --- Vibe scoring / matching ---
INTROVERT_MARKERS = ["quiet","chill","introspective","solo","books","thinking","calm",
    "reflective","depth","minimal","cozy","peace","listen","observe","private",
    "philosophical","deep","introverted","writing","music","art","solitude"]
EXTROVERT_MARKERS = ["social","energy","adventure","outgoing","people","talk","vibrant",
    "spontaneous","meet","explore","loud","fun","party","group","active","dynamic",
    "passionate","extroverted","travel","sports","dancing","networking"]

def compute_vibe_type(vibe_text: str) -> str:
    words = vibe_text.lower().split()
    i = sum(1 for w in words if w in INTROVERT_MARKERS)
    e = sum(1 for w in words if w in EXTROVERT_MARKERS)
    if i > e: return "introvert"
    if e > i: return "extrovert"
    return "ambivert"

def match_score(a_vibe: str, b_vibe: str) -> float:
    def score(v):
        words = v.lower().split()
        i = sum(1 for w in words if w in INTROVERT_MARKERS)
        e = sum(1 for w in words if w in EXTROVERT_MARKERS)
        total = max(i + e, 1)
        return {"i": i/total, "e": e/total, "len": len(v)}
    sa, sb = score(a_vibe), score(b_vibe)
    polarity = abs(sa["i"] - sb["i"])
    length_ratio = min(sa["len"], sb["len"]) / max(sa["len"], sb["len"], 1)
    return (polarity * 0.6) + (length_ratio * 0.2) + (random.random() * 0.2)

# --- Message validation ---
def validate_message(content: str) -> tuple[bool, str]:
    if not content or not content.strip():
        return False, "message cannot be empty"
    if len(content) > 500:
        return False, "message too long (max 500 chars)"
    if re.search(r'\d', content):
        return False, "numbers are not allowed in cipher"
    if re.search(r'(https?://|www\.|\.com|\.org|\.net|\.io|\.co)', content, re.IGNORECASE):
        return False, "links are not allowed in cipher"
    if re.search(r'@\w+\.\w+', content):
        return False, "email addresses are not allowed"
    if re.search(r'(instagram|snapchat|telegram|whatsapp|discord|twitter|tiktok|facebook)', content, re.IGNORECASE):
        return False, "social media references are not allowed"
    return True, ""

# --- Pydantic models ---
class SignupRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=20, pattern=r'^[a-z0-9_]+$')
    display_name: str = Field(..., min_length=1, max_length=50)
    vibe: str = Field(..., min_length=10, max_length=150)
    avatar_id: int = Field(..., ge=1, le=10)
    public_key: str

class LoginRequest(BaseModel):
    username: str

class SendMessageRequest(BaseModel):
    sender_id: str
    content: str
    chat_type: str  # "direct" | "anon"

class UpdateVibeRequest(BaseModel):
    vibe: str = Field(..., min_length=10, max_length=150)

# --- Routes ---

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/auth/signup")
def signup(req: SignupRequest):
    db = get_db()
    existing = db.execute("SELECT id FROM users WHERE username = ?", (req.username,)).fetchone()
    if existing:
        db.close()
        raise HTTPException(400, "username already taken")
    user_id = str(uuid.uuid4())
    vibe_type = compute_vibe_type(req.vibe)
    db.execute(
        "INSERT INTO users (id, username, display_name, vibe, vibe_type, avatar_id, public_key) VALUES (?,?,?,?,?,?,?)",
        (user_id, req.username, req.display_name, req.vibe, vibe_type, req.avatar_id, req.public_key)
    )
    db.commit()
    db.close()
    return {"user_id": user_id, "username": req.username, "vibe_type": vibe_type,
            "token": create_token(user_id, req.username)}

@app.post("/auth/login")
def login(req: LoginRequest):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username = ?", (req.username,)).fetchone()
    db.close()
    if not user:
        raise HTTPException(404, "user not found")
    return {"user_id": user["id"], "username": user["username"], "vibe_type": user["vibe_type"],
            "avatar_id": user["avatar_id"], "token": create_token(user["id"], user["username"])}

@app.get("/feed")
def get_feed(user_id: str, page: int = 0, auth=Depends(require_auth)):
    db = get_db()
    me = db.execute("SELECT vibe_type FROM users WHERE id = ?", (user_id,)).fetchone()
    if not me:
        db.close()
        raise HTTPException(404, "user not found")
    # Complementary vibe logic
    my_type = me["vibe_type"]
    opposites = {"introvert": "extrovert", "extrovert": "introvert", "ambivert": "ambivert"}
    target = opposites[my_type]
    offset = page * 20
    users = db.execute(
        "SELECT id, username, vibe, vibe_type, avatar_id FROM users WHERE id != ? AND vibe_type = ? LIMIT 20 OFFSET ?",
        (user_id, target, offset)
    ).fetchall()
    db.close()
    return {"users": [dict(u) for u in users], "page": page}

@app.post("/anon/join-queue")
async def join_queue(body: dict, auth=Depends(require_auth)):
    user_id = body["user_id"]
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        db.close()
        raise HTTPException(404, "user not found")
    # Remove existing queue entry
    db.execute("DELETE FROM anon_queue WHERE user_id = ?", (user_id,))
    db.execute("INSERT INTO anon_queue (id, user_id, vibe_type) VALUES (?,?,?)",
               (str(uuid.uuid4()), user_id, user["vibe_type"]))
    # Try to match
    opposites = {"introvert": "extrovert", "extrovert": "introvert", "ambivert": "ambivert"}
    target = opposites[user["vibe_type"]]
    match = db.execute(
        "SELECT * FROM anon_queue WHERE vibe_type = ? AND user_id != ? ORDER BY joined_at LIMIT 1",
        (target, user_id)
    ).fetchone()
    if match:
        # Create session
        session_id = str(uuid.uuid4())
        expires_at = (datetime.utcnow() + timedelta(minutes=ANON_SESSION_MINUTES)).isoformat()
        db.execute(
            "INSERT INTO anon_sessions (id, user1_id, user2_id, expires_at) VALUES (?,?,?,?)",
            (session_id, user_id, match["user_id"], expires_at)
        )
        db.execute("DELETE FROM anon_queue WHERE user_id IN (?,?)", (user_id, match["user_id"]))
        db.commit()
        partner = db.execute("SELECT vibe FROM users WHERE id = ?", (match["user_id"],)).fetchone()
        db.close()
        await manager.send(match["user_id"], {"type": "match_found", "session_id": session_id,
            "expires_at": expires_at, "partner_vibe": user["vibe"]})
        return {"status": "matched", "session_id": session_id, "expires_at": expires_at,
                "partner_vibe": partner["vibe"]}
    db.commit()
    db.close()
    return {"status": "waiting"}

@app.get("/anon/check-match")
def check_match(user_id: str, auth=Depends(require_auth)):
    db = get_db()
    session = db.execute(
        "SELECT * FROM anon_sessions WHERE (user1_id=? OR user2_id=?) AND active=1 ORDER BY started_at DESC LIMIT 1",
        (user_id, user_id)
    ).fetchone()
    if not session:
        in_queue = db.execute("SELECT id FROM anon_queue WHERE user_id = ?", (user_id,)).fetchone()
        db.close()
        return {"status": "waiting" if in_queue else "not_in_queue"}
    partner_id = session["user2_id"] if session["user1_id"] == user_id else session["user1_id"]
    partner = db.execute("SELECT vibe FROM users WHERE id = ?", (partner_id,)).fetchone()
    db.close()
    return {"status": "matched", "session_id": session["id"],
            "expires_at": session["expires_at"], "partner_vibe": partner["vibe"]}

@app.post("/anon/{session_id}/end")
async def end_anon_session(session_id: str, body: dict, auth=Depends(require_auth)):
    user_id = body["user_id"]
    db = get_db()
    session = db.execute("SELECT * FROM anon_sessions WHERE id = ?", (session_id,)).fetchone()
    if not session:
        db.close()
        raise HTTPException(404, "session not found")
    db.execute("UPDATE anon_sessions SET active = 0 WHERE id = ?", (session_id,))
    db.commit()
    partner_id = session["user2_id"] if session["user1_id"] == user_id else session["user1_id"]
    db.close()
    await manager.send(partner_id, {"type": "session_ended", "session_id": session_id})
    return {"status": "ended"}

@app.post("/anon/{session_id}/convert")
async def convert_to_direct(session_id: str, body: dict, auth=Depends(require_auth)):
    user_id = body["user_id"]
    db = get_db()
    session = db.execute("SELECT * FROM anon_sessions WHERE id = ? AND active = 1", (session_id,)).fetchone()
    if not session:
        db.close()
        raise HTTPException(404, "session not found or expired")
    partner_id = session["user2_id"] if session["user1_id"] == user_id else session["user1_id"]
    existing_request = session["connect_request_from"]
    if existing_request and existing_request != user_id:
        # Both agreed — create direct chat
        direct_id = str(uuid.uuid4())
        u1, u2 = sorted([user_id, partner_id])
        try:
            db.execute("INSERT INTO direct_chats (id, user1_id, user2_id) VALUES (?,?,?)", (direct_id, u1, u2))
        except sqlite3.IntegrityError:
            row = db.execute("SELECT id FROM direct_chats WHERE user1_id=? AND user2_id=?", (u1, u2)).fetchone()
            direct_id = row["id"]
        db.execute("UPDATE anon_sessions SET active=0, converted_to_direct=1 WHERE id=?", (session_id,))
        db.commit()
        db.close()
        await manager.broadcast([user_id, partner_id], {"type": "connect_accepted",
            "session_id": session_id, "direct_chat_id": direct_id})
        return {"status": "connected", "direct_chat_id": direct_id}
    else:
        db.execute("UPDATE anon_sessions SET connect_request_from=? WHERE id=?", (user_id, session_id))
        db.commit()
        db.close()
        await manager.send(partner_id, {"type": "connect_request", "session_id": session_id})
        return {"status": "request_sent"}

@app.post("/direct/create")
def create_direct(body: dict, auth=Depends(require_auth)):
    u1, u2 = sorted([body["user1_id"], body["user2_id"]])
    db = get_db()
    existing = db.execute("SELECT id FROM direct_chats WHERE user1_id=? AND user2_id=?", (u1, u2)).fetchone()
    if existing:
        db.close()
        return {"chat_id": existing["id"]}
    chat_id = str(uuid.uuid4())
    db.execute("INSERT INTO direct_chats (id, user1_id, user2_id) VALUES (?,?,?)", (chat_id, u1, u2))
    db.commit()
    db.close()
    return {"chat_id": chat_id}

@app.get("/direct/list")
def list_direct(user_id: str, auth=Depends(require_auth)):
    db = get_db()
    chats = db.execute(
        "SELECT dc.*, u.username, u.avatar_id FROM direct_chats dc "
        "JOIN users u ON (CASE WHEN dc.user1_id=? THEN dc.user2_id ELSE dc.user1_id END) = u.id "
        "WHERE dc.user1_id=? OR dc.user2_id=? ORDER BY dc.created_at DESC",
        (user_id, user_id, user_id)
    ).fetchall()
    db.close()
    return {"chats": [dict(c) for c in chats]}

@app.post("/chat/{chat_id}/send")
async def send_message(chat_id: str, req: SendMessageRequest, auth=Depends(require_auth)):
    valid, reason = validate_message(req.content)
    if not valid:
        raise HTTPException(400, reason)
    msg_id = str(uuid.uuid4())
    db = get_db()
    db.execute(
        "INSERT INTO messages (id, chat_id, chat_type, sender_id, content) VALUES (?,?,?,?,?)",
        (msg_id, chat_id, req.chat_type, req.sender_id, req.content)
    )
    db.commit()
    # Find partner and push via WebSocket
    if req.chat_type == "direct":
        chat = db.execute("SELECT * FROM direct_chats WHERE id=?", (chat_id,)).fetchone()
        if chat:
            partner_id = chat["user2_id"] if chat["user1_id"] == req.sender_id else chat["user1_id"]
            await manager.send(partner_id, {"type": "message", "chat_id": chat_id,
                "chat_type": "direct", "message": {"id": msg_id, "sender_id": req.sender_id,
                "content": req.content, "created_at": datetime.utcnow().isoformat()}})
    elif req.chat_type == "anon":
        session = db.execute("SELECT * FROM anon_sessions WHERE id=?", (chat_id,)).fetchone()
        if session:
            partner_id = session["user2_id"] if session["user1_id"] == req.sender_id else session["user1_id"]
            await manager.send(partner_id, {"type": "message", "chat_id": chat_id,
                "chat_type": "anon", "message": {"id": msg_id, "sender_id": req.sender_id,
                "content": req.content, "created_at": datetime.utcnow().isoformat()}})
    db.close()
    return {"message_id": msg_id}

@app.get("/chat/{chat_id}/messages")
def get_messages(chat_id: str, limit: int = 50, offset: int = 0, auth=Depends(require_auth)):
    db = get_db()
    msgs = db.execute(
        "SELECT * FROM messages WHERE chat_id=? ORDER BY created_at ASC LIMIT ? OFFSET ?",
        (chat_id, limit, offset)
    ).fetchall()
    db.close()
    return {"messages": [dict(m) for m in msgs]}

@app.get("/user/{user_id}")
def get_user(user_id: str, auth=Depends(require_auth)):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    db.close()
    if not user:
        raise HTTPException(404, "user not found")
    return dict(user)

@app.put("/user/{user_id}/vibe")
def update_vibe(user_id: str, req: UpdateVibeRequest, auth=Depends(require_auth)):
    new_type = compute_vibe_type(req.vibe)
    db = get_db()
    db.execute("UPDATE users SET vibe=?, vibe_type=? WHERE id=?", (req.vibe, new_type, user_id))
    db.commit()
    db.close()
    return {"vibe": req.vibe, "vibe_type": new_type}

@app.websocket("/ws/{user_id}")
async def websocket_endpoint(ws: WebSocket, user_id: str, token: str):
    try:
        jwt.decode(token, SECRET, algorithms=["HS256"])
    except Exception:
        await ws.close(code=4001)
        return
    await manager.connect(user_id, ws)
    try:
        while True:
            data = await ws.receive_json()
            if data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        manager.disconnect(user_id)

# Serve frontend
app.mount("/", StaticFiles(directory="client", html=True), name="static")
```

---

## RATE LIMITING

Add `slowapi` to `requirements.txt`:
```
slowapi==0.1.9
```

```python
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Apply per-route:
@app.post("/auth/signup")
@limiter.limit("5/minute")
def signup(request: Request, req: SignupRequest): ...

@app.post("/anon/join-queue")
@limiter.limit("3/minute")
async def join_queue(request: Request, body: dict, auth=Depends(require_auth)): ...

@app.post("/chat/{chat_id}/send")
@limiter.limit("30/minute")
async def send_message(request: Request, chat_id: str, req: SendMessageRequest, auth=Depends(require_auth)): ...
```

---

## ENVIRONMENT VARIABLES

### `.env.example`
```bash
# Required
CIPHER_SECRET_KEY=change-this-to-a-long-random-string

# Optional — defaults shown
DATABASE_URL=cipher.db
ANON_SESSION_DURATION_MINUTES=60
CORS_ORIGINS=*
```

Load in development with:
```bash
pip install python-dotenv
# Add to server.py top:
from dotenv import load_dotenv
load_dotenv()
```

Add `python-dotenv==1.0.0` to `requirements.txt`.

---

## FRONTEND JS ARCHITECTURE

### State Object
```javascript
const state = {
  currentUser: null,       // { user_id, username, display_name, vibe_type, avatar_id, token }
  currentScreen: 'landing',
  currentChat: null,       // { chat_id, chat_type, partner }
  anonSession: null,       // { session_id, expires_at, partner_vibe, timer_interval }
  ws: null,                // WebSocket instance
  signupStep: 1,
  signupData: {}           // accumulates across signup steps
};
```

### Screen Router
```javascript
function showScreen(name) {
  document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
  document.getElementById(`screen-${name}`).classList.add('active');
  state.currentScreen = name;
}
// Screens: landing | signup | app | chat
// App sub-tabs: feed | anonymous | chats
function showTab(name) {
  document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  document.getElementById(`tab-${name}`).classList.add('active');
  document.querySelector(`[data-tab="${name}"]`).classList.add('active');
}
```

### TweetNaCl E2EE Flow
```javascript
// On signup — generate keypair, store in localStorage
const keyPair = nacl.box.keyPair();
const publicKeyB64 = nacl.util.encodeBase64(keyPair.publicKey);
const secretKeyB64 = nacl.util.encodeBase64(keyPair.secretKey);
localStorage.setItem('cipher_secret_key', secretKeyB64);
// Send publicKeyB64 to /auth/signup as public_key field

// Encrypt before sending a message
function encryptMessage(plaintext, recipientPublicKeyB64) {
  const theirPubKey = nacl.util.decodeBase64(recipientPublicKeyB64);
  const mySecKey = nacl.util.decodeBase64(localStorage.getItem('cipher_secret_key'));
  const nonce = nacl.randomBytes(nacl.box.nonceLength);
  const msgUint8 = nacl.util.decodeUTF8(plaintext);
  const encrypted = nacl.box(msgUint8, nonce, theirPubKey, mySecKey);
  return nacl.util.encodeBase64(nonce) + ':' + nacl.util.encodeBase64(encrypted);
}

// Decrypt on receive
function decryptMessage(ciphertext, senderPublicKeyB64) {
  const [nonceB64, encB64] = ciphertext.split(':');
  const nonce = nacl.util.decodeBase64(nonceB64);
  const enc = nacl.util.decodeBase64(encB64);
  const theirPubKey = nacl.util.decodeBase64(senderPublicKeyB64);
  const mySecKey = nacl.util.decodeBase64(localStorage.getItem('cipher_secret_key'));
  const decrypted = nacl.box.open(enc, nonce, theirPubKey, mySecKey);
  return decrypted ? nacl.util.encodeUTF8(decrypted) : '[encrypted message]';
}
```

### WebSocket Setup
```javascript
function connectWS() {
  const { user_id, token } = state.currentUser;
  state.ws = new WebSocket(`ws://${location.host}/ws/${user_id}?token=${token}`);
  state.ws.onmessage = (e) => handleWSEvent(JSON.parse(e.data));
  state.ws.onclose = () => setTimeout(connectWS, 3000); // auto-reconnect
}

function handleWSEvent(event) {
  switch (event.type) {
    case 'message':
      if (state.currentChat?.chat_id === event.chat_id) appendMessage(event.message);
      else showUnreadBadge(event.chat_id);
      break;
    case 'match_found':
      state.anonSession = { session_id: event.session_id, expires_at: event.expires_at,
                            partner_vibe: event.partner_vibe };
      openAnonChat(event.session_id, event.partner_vibe, event.expires_at);
      break;
    case 'session_expired':
    case 'session_ended':
      endAnonChatUI();
      break;
    case 'connect_request':
      showConnectPrompt(event.session_id);
      break;
    case 'connect_accepted':
      convertToDirect(event.direct_chat_id);
      break;
  }
}
```

### Anon Match Polling (fallback if WS unavailable)
```javascript
let pollInterval = null;
function startPolling(user_id) {
  pollInterval = setInterval(async () => {
    const res = await api('GET', `/anon/check-match?user_id=${user_id}`);
    if (res.status === 'matched') {
      clearInterval(pollInterval);
      state.anonSession = { session_id: res.session_id, expires_at: res.expires_at,
                            partner_vibe: res.partner_vibe };
      openAnonChat(res.session_id, res.partner_vibe, res.expires_at);
    }
  }, 3000);
}
```

### Signup Step Validation
```javascript
const STEP_VALIDATORS = {
  1: (data) => {
    if (!data.username) return 'username required';
    if (!/^[a-z0-9_]{3,20}$/.test(data.username)) return 'lowercase letters, numbers, underscores only (3-20 chars)';
    return null;
  },
  2: (data) => {
    if (!data.display_name?.trim()) return 'display name required';
    return null;
  },
  3: (data) => {
    if (!data.vibe || data.vibe.length < 10) return 'vibe must be at least 10 characters';
    if (data.vibe.length > 150) return 'vibe must be under 150 characters';
    return null;
  },
  4: (data) => {
    if (!data.avatar_id) return 'choose an avatar';
    return null;
  }
};
```

### Countdown Timer for Anon Chat
```javascript
function startAnonTimer(expires_at) {
  const timerEl = document.getElementById('anon-timer');
  function tick() {
    const remaining = new Date(expires_at) - new Date();
    if (remaining <= 0) { timerEl.textContent = 'EXPIRED'; endAnonChatUI(); return; }
    const m = Math.floor(remaining / 60000);
    const s = Math.floor((remaining % 60000) / 1000);
    timerEl.textContent = `${m}m ${String(s).padStart(2,'0')}s`;
  }
  tick();
  state.anonSession.timer_interval = setInterval(tick, 1000);
}
```

---

## DIGITALOCEAN APP SPEC

### `.do/app.yaml`
```yaml
name: cipher
region: nyc
services:
  - name: api
    source_dir: /
    github:
      repo: dhruvthebuilder/cipher
      branch: main
      deploy_on_push: true
    build_command: pip install -r requirements.txt
    run_command: uvicorn server:app --host 0.0.0.0 --port 8080
    http_port: 8080
    instance_count: 1
    instance_size_slug: basic-xxs
    health_check:
      http_path: /health
    envs:
      - key: CIPHER_SECRET_KEY
        scope: RUN_TIME
        type: SECRET
      - key: DATABASE_URL
        scope: RUN_TIME
        value: /var/data/cipher.db
      - key: ANON_SESSION_DURATION_MINUTES
        scope: RUN_TIME
        value: "60"
    routes:
      - path: /
```

---

## EXPANDED TEST SUITE

Add to `tests/test_api.py`:

```python
import time

def test_login():
    # Depends on test_signup having run first
    response = client.post("/auth/login", json={"username": "test_user"})
    # May 404 if running in isolation — create user first
    if response.status_code == 404:
        client.post("/auth/signup", json={
            "username": "test_user", "display_name": "Test Person",
            "vibe": "quiet reader who loves deep conversations",
            "avatar_id": 3, "public_key": "test-key-abc"
        })
        response = client.post("/auth/login", json={"username": "test_user"})
    assert response.status_code == 200
    assert "token" in response.json()

def _create_user(username, vibe, avatar_id=1):
    r = client.post("/auth/signup", json={
        "username": username, "display_name": username.replace("_", " ").title(),
        "vibe": vibe, "avatar_id": avatar_id, "public_key": f"key-{username}"
    })
    if r.status_code == 400:  # already exists
        r = client.post("/auth/login", json={"username": username})
    d = r.json()
    return d["user_id"], d["token"]

def _auth(token):
    return {"Authorization": f"Bearer {token}"}

def test_anon_queue_match():
    uid1, tok1 = _create_user("intro_tester", "quiet reflective deep thinker who loves books and solitude")
    uid2, tok2 = _create_user("extro_tester", "social energy adventure outgoing people lover party fun")

    r1 = client.post("/anon/join-queue", json={"user_id": uid1}, headers=_auth(tok1))
    assert r1.status_code == 200

    r2 = client.post("/anon/join-queue", json={"user_id": uid2}, headers=_auth(tok2))
    assert r2.status_code == 200
    data = r2.json()
    # One of them should match (may be uid1 matched uid2 or vice versa)
    assert data["status"] in ("matched", "waiting")

def test_feed_no_display_name():
    uid1, tok1 = _create_user("feed_intro", "quiet calm introspective minimal peace solo")
    _create_user("feed_extro", "social vibrant spontaneous energy meet people")

    r = client.get(f"/feed?user_id={uid1}", headers=_auth(tok1))
    assert r.status_code == 200
    for user in r.json()["users"]:
        assert "display_name" not in user
        assert "public_key" not in user

def test_feed_requires_auth():
    uid, _ = _create_user("auth_test_intro", "quiet calm introspective solo books deep")
    r = client.get(f"/feed?user_id={uid}")
    assert r.status_code == 422  # missing header

def test_direct_chat_create_and_message():
    uid1, tok1 = _create_user("dm_user_one", "quiet reflective deep thinking books minimal")
    uid2, tok2 = _create_user("dm_user_two", "social outgoing energy adventure vibrant people")

    r = client.post("/direct/create", json={"user1_id": uid1, "user2_id": uid2}, headers=_auth(tok1))
    assert r.status_code == 200
    chat_id = r.json()["chat_id"]

    msg = client.post(f"/chat/{chat_id}/send",
                      json={"sender_id": uid1, "content": "hello there how are you", "chat_type": "direct"},
                      headers=_auth(tok1))
    assert msg.status_code == 200

    msgs = client.get(f"/chat/{chat_id}/messages", headers=_auth(tok1))
    assert msgs.status_code == 200
    assert len(msgs.json()["messages"]) >= 1
    assert msgs.json()["messages"][0]["content"] == "hello there how are you"

def test_direct_chat_idempotent():
    uid1, tok1 = _create_user("idem_one", "quiet reflective deep thinking books")
    uid2, tok2 = _create_user("idem_two", "social outgoing energy adventure")

    r1 = client.post("/direct/create", json={"user1_id": uid1, "user2_id": uid2}, headers=_auth(tok1))
    r2 = client.post("/direct/create", json={"user1_id": uid1, "user2_id": uid2}, headers=_auth(tok1))
    assert r1.json()["chat_id"] == r2.json()["chat_id"]

def test_message_empty():
    uid, tok = _create_user("empty_msg_user", "quiet calm reflective books minimal")
    r = client.post("/chat/any-id/send",
                    json={"sender_id": uid, "content": "   ", "chat_type": "direct"},
                    headers=_auth(tok))
    assert r.status_code == 400

def test_message_too_long():
    uid, tok = _create_user("long_msg_user", "quiet calm reflective books minimal")
    r = client.post("/chat/any-id/send",
                    json={"sender_id": uid, "content": "a" * 501, "chat_type": "direct"},
                    headers=_auth(tok))
    assert r.status_code == 400

def test_vibe_update():
    uid, tok = _create_user("vibe_updater", "quiet calm reflective books minimal")
    r = client.put(f"/user/{uid}/vibe",
                   json={"vibe": "social energy adventure outgoing vibrant people"},
                   headers=_auth(tok))
    assert r.status_code == 200
    assert r.json()["vibe_type"] == "extrovert"

def test_get_user_reveals_display_name():
    uid, tok = _create_user("reveal_test", "quiet calm reflective books minimal")
    r = client.get(f"/user/{uid}", headers=_auth(tok))
    assert r.status_code == 200
    assert "display_name" in r.json()
```

---

## DOCKER COMPOSE (local dev)

### `docker-compose.yml`
```yaml
version: '3.8'
services:
  api:
    build: .
    ports:
      - "8000:8000"
    volumes:
      - ./cipher.db:/app/cipher.db
      - ./client:/app/client
    environment:
      - CIPHER_SECRET_KEY=local-dev-secret
      - DATABASE_URL=cipher.db
      - ANON_SESSION_DURATION_MINUTES=60
    command: uvicorn server:app --host 0.0.0.0 --port 8000 --reload
```

Add to `.dockerignore`:
```
__pycache__/
*.pyc
*.db
.env
venv/
.venv/
.pytest_cache/
tests/
```

---

## UPDATED requirements.txt

```
fastapi==0.104.1
uvicorn[standard]==0.24.0
python-multipart==0.0.6
pynacl==1.5.0
pyjwt==2.8.0
slowapi==0.1.9
python-dotenv==1.0.0
```