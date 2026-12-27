from pathlib import Path

from server.auth import AuthStore, hash_password, hash_token, verify_password


def test_password_hash_verifies_and_rejects_wrong_secret():
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$")
    assert "correct horse" not in stored
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong horse", stored)
    assert not verify_password("correct horse", "not-a-hash")


def test_session_is_opaque_and_revocation_clears_access(tmp_path: Path):
    store = AuthStore(tmp_path / "club.sqlite")
    assert store.mode() == "local"
    club, owner = store.create_club("Harbor", "Alex", "password1")
    store.set_mode("club")
    player = store.add_member(club["id"], "Sam", "password2", "player")
    token = store.create_session(player["id"], club["id"])
    assert token != player["id"]
    assert hash_token(token) != token
    session = store.resolve_session(token)
    assert session is not None
    assert session["memberId"] == player["id"]
    assert session["clubId"] == club["id"]
    assert session["role"] == "player"
    assert session["owner"] is False
    store.update_member(club["id"], player["id"], {"revoked": True})
    assert store.resolve_session(token) is None
    assert store.authenticate(club["id"], "Sam", "password2") is None
    owner_token = store.create_session(owner["id"], club["id"])
    owner_session = store.resolve_session(owner_token)
    assert owner_session is not None
    assert owner_session["owner"] is True


def test_owner_cannot_be_revoked_until_transfer(tmp_path: Path):
    store = AuthStore(tmp_path / "club.sqlite")
    club, owner = store.create_club("Harbor", "Alex", "password1")
    coach = store.add_member(club["id"], "Riley", "password3", "coach")
    try:
        store.update_member(club["id"], owner["id"], {"revoked": True})
        raise AssertionError("owner revoke should fail")
    except ValueError:
        pass
    store.transfer_owner(club["id"], coach["id"])
    moved = store.get_club(club["id"])
    assert moved is not None
    assert moved["ownerId"] == coach["id"]
    updated = store.get_member(coach["id"])
    assert updated is not None
    assert updated["role"] == "admin"
    store.update_member(club["id"], owner["id"], {"revoked": True})
    revoked = store.get_member(owner["id"])
    assert revoked is not None
    assert revoked["revoked"] is True
