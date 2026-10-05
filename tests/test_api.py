import pytest
from fastapi.testclient import TestClient
from server import app

client = TestClient(app)


def _create_user(username, vibe, avatar_id=1, display_name=None):
    r = client.post("/auth/signup", json={
        "username": username,
        "display_name": display_name or username.replace("_", " ").title(),
        "vibe": vibe,
        "avatar_id": avatar_id,
        "public_key": f"key-{username}",
    })
    if r.status_code == 400:
        r = client.post("/auth/login", json={"username": username})
    d = r.json()
    return d["user_id"], d["token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_signup():
    response = client.post("/auth/signup", json={
        "username": "test_user",
        "display_name": "Test Person",
        "vibe": "quiet reader who loves deep conversations",
        "avatar_id": 3,
        "public_key": "test-key-abc",
    })
    assert response.status_code == 200
    data = response.json()
    assert data["username"] == "test_user"
    assert "user_id" in data
    assert "token" in data


def test_signup_duplicate():
    client.post("/auth/signup", json={
        "username": "dupe_test",
        "display_name": "Dupe",
        "vibe": "testing duplicate prevention logic here",
        "avatar_id": 1,
        "public_key": "key-1",
    })
    response = client.post("/auth/signup", json={
        "username": "dupe_test",
        "display_name": "Dupe Again",
        "vibe": "testing duplicate prevention logic here",
        "avatar_id": 2,
        "public_key": "key-2",
    })
    assert response.status_code == 400


def test_login():
    _create_user("login_tester", "quiet calm introspective solo books deep minimal")
    response = client.post("/auth/login", json={"username": "login_tester"})
    assert response.status_code == 200
    assert "token" in response.json()


def test_login_not_found():
    response = client.post("/auth/login", json={"username": "no_such_user_xyzxyz"})
    assert response.status_code == 404


def test_feed_requires_auth():
    uid, _ = _create_user("auth_feed_test", "quiet calm introspective solo books deep")
    r = client.get(f"/feed?user_id={uid}")
    assert r.status_code == 422


def test_feed_returns_complementary():
    uid1, tok1 = _create_user("quiet_soul_f", "quiet reflective deep thinker who loves books and solitude calm")
    _create_user("party_starter_f", "social energy adventure outgoing people lover party fun vibrant")

    feed = client.get(f"/feed?user_id={uid1}", headers=_auth(tok1))
    assert feed.status_code == 200
    users = feed.json()["users"]
    usernames = [u["username"] for u in users]
    assert "party_starter_f" in usernames


def test_feed_no_display_name():
    uid1, tok1 = _create_user("feed_intro_nd", "quiet calm introspective minimal peace solo books")
    _create_user("feed_extro_nd", "social vibrant spontaneous energy meet people outgoing")

    r = client.get(f"/feed?user_id={uid1}", headers=_auth(tok1))
    assert r.status_code == 200
    for user in r.json()["users"]:
        assert "display_name" not in user
        assert "public_key" not in user


def test_message_validation_no_numbers():
    uid, tok = _create_user("num_test_user", "quiet calm reflective books minimal solitude")
    r = client.post("/chat/fake-id/send",
                    json={"sender_id": uid, "content": "call me at 9876543210", "chat_type": "direct"},
                    headers=_auth(tok))
    assert r.status_code == 400


def test_message_validation_no_urls():
    uid, tok = _create_user("url_test_user", "quiet calm reflective books minimal solitude")
    r = client.post("/chat/fake-id/send",
                    json={"sender_id": uid, "content": "check out https://example.com", "chat_type": "direct"},
                    headers=_auth(tok))
    assert r.status_code == 400


def test_message_validation_no_socials():
    uid, tok = _create_user("social_test_user", "quiet calm reflective books minimal solitude")
    r = client.post("/chat/fake-id/send",
                    json={"sender_id": uid, "content": "add me on instagram", "chat_type": "direct"},
                    headers=_auth(tok))
    assert r.status_code == 400


def test_message_empty():
    uid, tok = _create_user("empty_msg_u", "quiet calm reflective books minimal")
    r = client.post("/chat/any-id/send",
                    json={"sender_id": uid, "content": "   ", "chat_type": "direct"},
                    headers=_auth(tok))
    assert r.status_code == 400


def test_message_too_long():
    uid, tok = _create_user("long_msg_u", "quiet calm reflective books minimal")
    r = client.post("/chat/any-id/send",
                    json={"sender_id": uid, "content": "a" * 501, "chat_type": "direct"},
                    headers=_auth(tok))
    assert r.status_code == 400


def test_direct_chat_create_and_message():
    uid1, tok1 = _create_user("dm_one", "quiet reflective deep thinking books minimal")
    uid2, tok2 = _create_user("dm_two", "social outgoing energy adventure vibrant people")

    r = client.post("/direct/create",
                    json={"user1_id": uid1, "user2_id": uid2},
                    headers=_auth(tok1))
    assert r.status_code == 200
    chat_id = r.json()["chat_id"]

    msg = client.post(f"/chat/{chat_id}/send",
                      json={"sender_id": uid1, "content": "hello there how are you doing", "chat_type": "direct"},
                      headers=_auth(tok1))
    assert msg.status_code == 200

    msgs = client.get(f"/chat/{chat_id}/messages", headers=_auth(tok1))
    assert msgs.status_code == 200
    assert len(msgs.json()["messages"]) >= 1


def test_direct_chat_idempotent():
    uid1, tok1 = _create_user("idem_one_u", "quiet reflective deep thinking books")
    uid2, _ = _create_user("idem_two_u", "social outgoing energy adventure people")

    r1 = client.post("/direct/create", json={"user1_id": uid1, "user2_id": uid2}, headers=_auth(tok1))
    r2 = client.post("/direct/create", json={"user1_id": uid1, "user2_id": uid2}, headers=_auth(tok1))
    assert r1.json()["chat_id"] == r2.json()["chat_id"]


def test_vibe_update():
    uid, tok = _create_user("vibe_upd_u", "quiet calm reflective books minimal")
    r = client.put(f"/user/{uid}/vibe",
                   json={"vibe": "social energy adventure outgoing vibrant people networking"},
                   headers=_auth(tok))
    assert r.status_code == 200
    assert r.json()["vibe_type"] == "extrovert"


def test_get_user_reveals_display_name():
    uid, tok = _create_user("reveal_u", "quiet calm reflective books minimal", display_name="Real Name Here")
    r = client.get(f"/user/{uid}", headers=_auth(tok))
    assert r.status_code == 200
    data = r.json()
    assert "display_name" in data
    assert data["display_name"] == "Real Name Here"


def test_anon_queue_match():
    uid1, tok1 = _create_user("intro_q", "quiet reflective deep thinker who loves books and solitude calm")
    uid2, tok2 = _create_user("extro_q", "social energy adventure outgoing people lover party fun vibrant")

    r1 = client.post("/anon/join-queue", json={"user_id": uid1}, headers=_auth(tok1))
    assert r1.status_code == 200

    r2 = client.post("/anon/join-queue", json={"user_id": uid2}, headers=_auth(tok2))
    assert r2.status_code == 200
    data = r2.json()
    assert data["status"] in ("matched", "waiting")


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_messages_since_excludes_older():
    uid1, tok1 = _create_user("since_one", "quiet reflective deep thinking books minimal")
    uid2, _ = _create_user("since_two", "social outgoing energy adventure vibrant people")
    chat_id = client.post("/direct/create", json={"user1_id": uid1, "user2_id": uid2}, headers=_auth(tok1)).json()["chat_id"]

    client.post(f"/chat/{chat_id}/send", json={"sender_id": uid1, "content": "first message here", "chat_type": "direct"}, headers=_auth(tok1))
    first_created_at = client.get(f"/chat/{chat_id}/messages", headers=_auth(tok1)).json()["messages"][-1]["created_at"]
    client.post(f"/chat/{chat_id}/send", json={"sender_id": uid1, "content": "second message here", "chat_type": "direct"}, headers=_auth(tok1))

    r = client.get(f"/chat/{chat_id}/messages?since={first_created_at}", headers=_auth(tok1))
    assert r.status_code == 200
    msgs = r.json()["messages"]
    assert len(msgs) == 1
    assert msgs[0]["content"] == "second message here"


def test_anon_status_round_trip():
    uid1, tok1 = _create_user("status_intro", "quiet reflective deep thinker who loves books and solitude calm")
    uid2, tok2 = _create_user("status_extro", "social energy adventure outgoing people lover party fun vibrant")

    client.post("/anon/join-queue", json={"user_id": uid1}, headers=_auth(tok1))
    data = client.post("/anon/join-queue", json={"user_id": uid2}, headers=_auth(tok2)).json()
    assert data["status"] == "matched"
    session_id = data["session_id"]

    status = client.get(f"/anon/{session_id}/status?user_id={uid1}", headers=_auth(tok1)).json()
    assert status["active"] is True
    assert status["converted_to_direct"] is False
    assert status["direct_chat_id"] is None

    client.post(f"/anon/{session_id}/convert", json={"user_id": uid1}, headers=_auth(tok1))
    convert2 = client.post(f"/anon/{session_id}/convert", json={"user_id": uid2}, headers=_auth(tok2)).json()
    assert convert2["status"] == "connected"

    status = client.get(f"/anon/{session_id}/status?user_id={uid1}", headers=_auth(tok1)).json()
    assert status["converted_to_direct"] is True
    assert status["direct_chat_id"] == convert2["direct_chat_id"]


def test_anon_status_not_found():
    uid, tok = _create_user("status_missing_u", "quiet calm reflective books minimal")
    r = client.get(f"/anon/no-such-session/status?user_id={uid}", headers=_auth(tok))
    assert r.status_code == 404
