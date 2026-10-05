import os, re, uuid, random, sqlite3
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from typing import Optional

import jwt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Header, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from dotenv import load_dotenv

load_dotenv()

# --- Config ---
SECRET = os.environ.get("CIPHER_SECRET_KEY", "dev-secret-change-in-prod")
DB_URL = os.environ.get("DATABASE_URL", "cipher.db")
USE_POSTGRES = DB_URL.startswith("postgres://") or DB_URL.startswith("postgresql://")
ANON_SESSION_MINUTES = int(os.environ.get("ANON_SESSION_DURATION_MINUTES", "60"))
TESTING = os.environ.get("TESTING", "0") == "1"

if USE_POSTGRES:
    import psycopg2
    import psycopg2.extras

    PG_URL = DB_URL.replace("postgres://", "postgresql://", 1)

    class _PGConn:
        """Wraps a psycopg2 connection so call sites can keep using the
        sqlite3.Connection-style API (`.execute(sql, params).fetchone()`)."""

        def __init__(self, conn):
            self._conn = conn

        def execute(self, sql, params=()):
            cur = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(sql.replace("?", "%s"), params)
            return cur

        def executescript(self, script):
            self._conn.cursor().execute(script)

        def commit(self):
            self._conn.commit()

        def close(self):
            self._conn.close()

# --- Rate limiter ---
limiter = Limiter(key_func=get_remote_address)

def _limit(rate: str):
    """Rate limit decorator — disabled during tests."""
    if TESTING:
        def noop(func): return func
        return noop
    return limiter.limit(rate)

# --- DB ---
# active/converted_to_direct are plain INTEGER (not BOOLEAN) even on Postgres:
# the app reads/writes them as 0/1 everywhere, and Postgres has no implicit
# int<->boolean cast, so BOOLEAN would reject those same literals.
_SCHEMA_SQLITE = """
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL,
        vibe TEXT NOT NULL,
        vibe_type TEXT NOT NULL,
        avatar_id INTEGER NOT NULL,
        public_key TEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS anon_sessions (
        id TEXT PRIMARY KEY,
        user1_id TEXT NOT NULL,
        user2_id TEXT NOT NULL,
        started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        expires_at DATETIME NOT NULL,
        active INTEGER DEFAULT 1,
        converted_to_direct INTEGER DEFAULT 0,
        connect_request_from TEXT,
        FOREIGN KEY(user1_id) REFERENCES users(id),
        FOREIGN KEY(user2_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS direct_chats (
        id TEXT PRIMARY KEY,
        user1_id TEXT NOT NULL,
        user2_id TEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user1_id) REFERENCES users(id),
        FOREIGN KEY(user2_id) REFERENCES users(id),
        UNIQUE(user1_id, user2_id)
    );
    CREATE TABLE IF NOT EXISTS messages (
        id TEXT PRIMARY KEY,
        chat_id TEXT NOT NULL,
        chat_type TEXT NOT NULL,
        sender_id TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(sender_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS anon_queue (
        id TEXT PRIMARY KEY,
        user_id TEXT UNIQUE NOT NULL,
        vibe_type TEXT NOT NULL,
        joined_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
"""

_SCHEMA_POSTGRES = _SCHEMA_SQLITE.replace("DATETIME", "TIMESTAMP")


def get_db():
    if USE_POSTGRES:
        return _PGConn(psycopg2.connect(PG_URL))
    conn = sqlite3.connect(DB_URL)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript(_SCHEMA_POSTGRES if USE_POSTGRES else _SCHEMA_SQLITE)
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

    async def broadcast(self, user_ids: list, data: dict):
        for uid in user_ids:
            await self.send(uid, data)

manager = ConnectionManager()

# Initialize DB at import time so tests work without triggering lifespan
init_db()

# --- App lifecycle ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="CIPHER", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Auth helpers ---
def create_token(user_id: str, username: str) -> str:
    payload = {
        "user_id": user_id,
        "username": username,
        "exp": datetime.utcnow() + timedelta(days=7),
    }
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
INTROVERT_MARKERS = [
    "quiet", "chill", "introspective", "solo", "books", "thinking",
    "calm", "reflective", "depth", "minimal", "cozy", "peace",
    "listen", "observe", "private", "philosophical", "deep",
    "introverted", "writing", "music", "art", "solitude",
]
EXTROVERT_MARKERS = [
    "social", "energy", "adventure", "outgoing", "people", "talk",
    "vibrant", "spontaneous", "meet", "explore", "loud", "fun",
    "party", "group", "active", "dynamic", "passionate",
    "extroverted", "travel", "sports", "dancing", "networking",
]

def compute_vibe_type(vibe_text: str) -> str:
    words = vibe_text.lower().split()
    i = sum(1 for w in words if w in INTROVERT_MARKERS)
    e = sum(1 for w in words if w in EXTROVERT_MARKERS)
    if i > e:
        return "introvert"
    if e > i:
        return "extrovert"
    return "ambivert"

def match_score(a_vibe: str, b_vibe: str) -> float:
    def score(v):
        words = v.lower().split()
        i = sum(1 for w in words if w in INTROVERT_MARKERS)
        e = sum(1 for w in words if w in EXTROVERT_MARKERS)
        total = max(i + e, 1)
        return {"i": i / total, "e": e / total, "len": len(v)}
    sa, sb = score(a_vibe), score(b_vibe)
    polarity = abs(sa["i"] - sb["i"])
    length_ratio = min(sa["len"], sb["len"]) / max(sa["len"], sb["len"], 1)
    return (polarity * 0.6) + (length_ratio * 0.2) + (random.random() * 0.2)

# --- Message validation ---
def validate_message(content: str) -> tuple:
    if not content or not content.strip():
        return False, "message cannot be empty"
    if len(content) > 500:
        return False, "message too long (max 500 chars)"
    if re.search(r"\d", content):
        return False, "numbers are not allowed in cipher"
    if re.search(r"(https?://|www\.|\.com|\.org|\.net|\.io|\.co)", content, re.IGNORECASE):
        return False, "links are not allowed in cipher"
    if re.search(r"@\w+\.\w+", content):
        return False, "email addresses are not allowed"
    if re.search(
        r"(instagram|snapchat|telegram|whatsapp|discord|twitter|tiktok|facebook)",
        content,
        re.IGNORECASE,
    ):
        return False, "social media references are not allowed"
    return True, ""

# --- Pydantic models ---
class SignupRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=20, pattern=r"^[a-z0-9_]+$")
    display_name: str = Field(..., min_length=1, max_length=50)
    vibe: str = Field(..., min_length=10, max_length=150)
    avatar_id: int = Field(..., ge=1, le=10)
    public_key: str

class LoginRequest(BaseModel):
    username: str

class SendMessageRequest(BaseModel):
    sender_id: str
    content: str
    chat_type: str

class UpdateVibeRequest(BaseModel):
    vibe: str = Field(..., min_length=10, max_length=150)

# --- Health ---
@app.get("/health")
def health():
    return {"status": "ok"}

# --- Auth ---
@app.post("/auth/signup")
@_limit("5/minute")
def signup(request: Request, req: SignupRequest):
    db = get_db()
    existing = db.execute("SELECT id FROM users WHERE username = ?", (req.username,)).fetchone()
    if existing:
        db.close()
        raise HTTPException(400, "username already taken")
    user_id = str(uuid.uuid4())
    vibe_type = compute_vibe_type(req.vibe)
    db.execute(
        "INSERT INTO users (id, username, display_name, vibe, vibe_type, avatar_id, public_key) VALUES (?,?,?,?,?,?,?)",
        (user_id, req.username, req.display_name, req.vibe, vibe_type, req.avatar_id, req.public_key),
    )
    db.commit()
    db.close()
    return {
        "user_id": user_id,
        "username": req.username,
        "display_name": req.display_name,
        "vibe_type": vibe_type,
        "avatar_id": req.avatar_id,
        "token": create_token(user_id, req.username),
    }

@app.post("/auth/login")
@_limit("10/minute")
def login(request: Request, req: LoginRequest):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username = ?", (req.username,)).fetchone()
    db.close()
    if not user:
        raise HTTPException(404, "user not found")
    return {
        "user_id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "vibe_type": user["vibe_type"],
        "avatar_id": user["avatar_id"],
        "token": create_token(user["id"], user["username"]),
    }

# --- Feed ---
@app.get("/feed")
def get_feed(user_id: str, page: int = 0, auth: dict = Depends(require_auth)):
    db = get_db()
    me = db.execute("SELECT vibe_type FROM users WHERE id = ?", (user_id,)).fetchone()
    if not me:
        db.close()
        raise HTTPException(404, "user not found")
    opposites = {"introvert": "extrovert", "extrovert": "introvert", "ambivert": "ambivert"}
    target = opposites[me["vibe_type"]]
    offset = page * 20
    users = db.execute(
        "SELECT id, username, vibe, vibe_type, avatar_id FROM users WHERE id != ? AND vibe_type = ? LIMIT 20 OFFSET ?",
        (user_id, target, offset),
    ).fetchall()
    db.close()
    return {"users": [dict(u) for u in users], "page": page}

# --- Anonymous ---
@app.post("/anon/join-queue")
@_limit("3/minute")
async def join_queue(request: Request, body: dict, auth: dict = Depends(require_auth)):
    user_id = body.get("user_id")
    if not user_id:
        raise HTTPException(400, "user_id required")
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        db.close()
        raise HTTPException(404, "user not found")
    db.execute("DELETE FROM anon_queue WHERE user_id = ?", (user_id,))
    db.execute(
        "INSERT INTO anon_queue (id, user_id, vibe_type) VALUES (?,?,?)",
        (str(uuid.uuid4()), user_id, user["vibe_type"]),
    )
    opposites = {"introvert": "extrovert", "extrovert": "introvert", "ambivert": "ambivert"}
    target = opposites[user["vibe_type"]]
    match = db.execute(
        "SELECT * FROM anon_queue WHERE vibe_type = ? AND user_id != ? ORDER BY joined_at LIMIT 1",
        (target, user_id),
    ).fetchone()
    if match:
        session_id = str(uuid.uuid4())
        expires_at = (datetime.utcnow() + timedelta(minutes=ANON_SESSION_MINUTES)).isoformat()
        db.execute(
            "INSERT INTO anon_sessions (id, user1_id, user2_id, expires_at) VALUES (?,?,?,?)",
            (session_id, user_id, match["user_id"], expires_at),
        )
        db.execute("DELETE FROM anon_queue WHERE user_id IN (?,?)", (user_id, match["user_id"]))
        db.commit()
        partner = db.execute("SELECT vibe FROM users WHERE id = ?", (match["user_id"],)).fetchone()
        db.close()
        await manager.send(
            match["user_id"],
            {"type": "match_found", "session_id": session_id, "expires_at": expires_at, "partner_vibe": user["vibe"]},
        )
        return {"status": "matched", "session_id": session_id, "expires_at": expires_at, "partner_vibe": partner["vibe"]}
    db.commit()
    db.close()
    return {"status": "waiting"}

@app.get("/anon/check-match")
def check_match(user_id: str, auth: dict = Depends(require_auth)):
    db = get_db()
    session = db.execute(
        "SELECT * FROM anon_sessions WHERE (user1_id=? OR user2_id=?) AND active=1 ORDER BY started_at DESC LIMIT 1",
        (user_id, user_id),
    ).fetchone()
    if not session:
        in_queue = db.execute("SELECT id FROM anon_queue WHERE user_id = ?", (user_id,)).fetchone()
        db.close()
        return {"status": "waiting" if in_queue else "not_in_queue"}
    partner_id = session["user2_id"] if session["user1_id"] == user_id else session["user1_id"]
    partner = db.execute("SELECT vibe FROM users WHERE id = ?", (partner_id,)).fetchone()
    db.close()
    return {
        "status": "matched",
        "session_id": session["id"],
        "expires_at": session["expires_at"],
        "partner_vibe": partner["vibe"],
    }

@app.get("/anon/{session_id}/status")
def anon_status(session_id: str, user_id: str, auth: dict = Depends(require_auth)):
    """Polled by clients in place of the 'session_ended'/'connect_request'/'connect_accepted'
    WebSocket pushes, which Vercel's Python runtime cannot deliver."""
    db = get_db()
    session = db.execute("SELECT * FROM anon_sessions WHERE id=?", (session_id,)).fetchone()
    if not session:
        db.close()
        raise HTTPException(404, "session not found")
    partner_id = session["user2_id"] if session["user1_id"] == user_id else session["user1_id"]
    direct_chat_id = None
    if session["converted_to_direct"]:
        u1, u2 = sorted([user_id, partner_id])
        row = db.execute(
            "SELECT id FROM direct_chats WHERE user1_id=? AND user2_id=?", (u1, u2)
        ).fetchone()
        direct_chat_id = row["id"] if row else None
    db.close()
    return {
        "active": bool(session["active"]),
        "connect_request_from": session["connect_request_from"],
        "converted_to_direct": bool(session["converted_to_direct"]),
        "direct_chat_id": direct_chat_id,
    }

@app.post("/anon/{session_id}/end")
async def end_anon_session(session_id: str, body: dict, auth: dict = Depends(require_auth)):
    user_id = body.get("user_id")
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
async def convert_to_direct(session_id: str, body: dict, auth: dict = Depends(require_auth)):
    user_id = body.get("user_id")
    db = get_db()
    session = db.execute(
        "SELECT * FROM anon_sessions WHERE id = ? AND active = 1", (session_id,)
    ).fetchone()
    if not session:
        db.close()
        raise HTTPException(404, "session not found or expired")
    partner_id = session["user2_id"] if session["user1_id"] == user_id else session["user1_id"]
    existing_request = session["connect_request_from"]
    if existing_request and existing_request != user_id:
        direct_id = str(uuid.uuid4())
        u1, u2 = sorted([user_id, partner_id])
        try:
            db.execute(
                "INSERT INTO direct_chats (id, user1_id, user2_id) VALUES (?,?,?)", (direct_id, u1, u2)
            )
        except sqlite3.IntegrityError:
            row = db.execute(
                "SELECT id FROM direct_chats WHERE user1_id=? AND user2_id=?", (u1, u2)
            ).fetchone()
            direct_id = row["id"]
        db.execute(
            "UPDATE anon_sessions SET active=0, converted_to_direct=1 WHERE id=?", (session_id,)
        )
        db.commit()
        db.close()
        await manager.broadcast(
            [user_id, partner_id],
            {"type": "connect_accepted", "session_id": session_id, "direct_chat_id": direct_id},
        )
        return {"status": "connected", "direct_chat_id": direct_id}
    else:
        db.execute("UPDATE anon_sessions SET connect_request_from=? WHERE id=?", (user_id, session_id))
        db.commit()
        db.close()
        await manager.send(partner_id, {"type": "connect_request", "session_id": session_id})
        return {"status": "request_sent"}

# --- Direct chats ---
@app.post("/direct/create")
def create_direct(body: dict, auth: dict = Depends(require_auth)):
    u1, u2 = sorted([body["user1_id"], body["user2_id"]])
    db = get_db()
    existing = db.execute(
        "SELECT id FROM direct_chats WHERE user1_id=? AND user2_id=?", (u1, u2)
    ).fetchone()
    if existing:
        db.close()
        return {"chat_id": existing["id"]}
    chat_id = str(uuid.uuid4())
    db.execute("INSERT INTO direct_chats (id, user1_id, user2_id) VALUES (?,?,?)", (chat_id, u1, u2))
    db.commit()
    db.close()
    return {"chat_id": chat_id}

@app.get("/direct/list")
def list_direct(user_id: str, auth: dict = Depends(require_auth)):
    db = get_db()
    chats = db.execute(
        """SELECT dc.id, dc.created_at, u.id as partner_id, u.username, u.avatar_id, u.vibe
           FROM direct_chats dc
           JOIN users u ON (CASE WHEN dc.user1_id=? THEN dc.user2_id ELSE dc.user1_id END) = u.id
           WHERE dc.user1_id=? OR dc.user2_id=?
           ORDER BY dc.created_at DESC""",
        (user_id, user_id, user_id),
    ).fetchall()
    db.close()
    return {"chats": [dict(c) for c in chats]}

# --- Messages ---
@app.post("/chat/{chat_id}/send")
@_limit("30/minute")
async def send_message(request: Request, chat_id: str, req: SendMessageRequest, auth: dict = Depends(require_auth)):
    valid, reason = validate_message(req.content)
    if not valid:
        raise HTTPException(400, reason)
    msg_id = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    db = get_db()
    db.execute(
        "INSERT INTO messages (id, chat_id, chat_type, sender_id, content, created_at) VALUES (?,?,?,?,?,?)",
        (msg_id, chat_id, req.chat_type, req.sender_id, req.content, now),
    )
    db.commit()
    push_data = {
        "type": "message",
        "chat_id": chat_id,
        "chat_type": req.chat_type,
        "message": {"id": msg_id, "sender_id": req.sender_id, "content": req.content, "created_at": now},
    }
    if req.chat_type == "direct":
        chat = db.execute("SELECT * FROM direct_chats WHERE id=?", (chat_id,)).fetchone()
        if chat:
            partner_id = chat["user2_id"] if chat["user1_id"] == req.sender_id else chat["user1_id"]
            await manager.send(partner_id, push_data)
    elif req.chat_type == "anon":
        session = db.execute("SELECT * FROM anon_sessions WHERE id=?", (chat_id,)).fetchone()
        if session:
            partner_id = session["user2_id"] if session["user1_id"] == req.sender_id else session["user1_id"]
            await manager.send(partner_id, push_data)
    db.close()
    return {"message_id": msg_id, "created_at": now}

@app.get("/chat/{chat_id}/messages")
def get_messages(chat_id: str, limit: int = 50, offset: int = 0, since: Optional[str] = None, auth: dict = Depends(require_auth)):
    db = get_db()
    if since:
        msgs = db.execute(
            "SELECT * FROM messages WHERE chat_id=? AND created_at > ? ORDER BY created_at ASC LIMIT ?",
            (chat_id, since, limit),
        ).fetchall()
    else:
        msgs = db.execute(
            "SELECT * FROM messages WHERE chat_id=? ORDER BY created_at ASC LIMIT ? OFFSET ?",
            (chat_id, limit, offset),
        ).fetchall()
    db.close()
    return {"messages": [dict(m) for m in msgs]}

# --- User ---
@app.get("/user/{user_id}")
def get_user(user_id: str, auth: dict = Depends(require_auth)):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    db.close()
    if not user:
        raise HTTPException(404, "user not found")
    return dict(user)

@app.put("/user/{user_id}/vibe")
def update_vibe(user_id: str, req: UpdateVibeRequest, auth: dict = Depends(require_auth)):
    new_type = compute_vibe_type(req.vibe)
    db = get_db()
    db.execute("UPDATE users SET vibe=?, vibe_type=? WHERE id=?", (req.vibe, new_type, user_id))
    db.commit()
    db.close()
    return {"vibe": req.vibe, "vibe_type": new_type}

# --- WebSocket ---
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

# --- Serve frontend (must be last) ---
app.mount("/", StaticFiles(directory="client", html=True), name="static")
