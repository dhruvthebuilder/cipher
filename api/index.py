import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

db_url = os.environ.get("DATABASE_URL", "")
if not db_url:
    # No DATABASE_URL set -> ephemeral SQLite. Data is lost on every cold start.
    # Set DATABASE_URL to a Postgres connection string in Vercel env vars to persist.
    os.environ["DATABASE_URL"] = "/tmp/cipher.db"

from server import app
