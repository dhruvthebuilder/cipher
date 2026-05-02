import os
import tempfile

# Must be set before server.py is imported by test_api.py
os.environ["TESTING"] = "1"
os.environ["CIPHER_SECRET_KEY"] = "test-secret-key"

# Use a fresh temp DB per test session
_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_db.close()
os.environ["DATABASE_URL"] = _db.name
