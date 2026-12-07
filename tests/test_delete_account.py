import pytest
from conftest import BUDI_HASH, BUDI_ID, FakeDB
from fastapi.testclient import TestClient

from legaloo.repositories.user_repository import UserRow


def _delete(client: TestClient, auth: dict[str, str], password: object):
    return client.request("DELETE", "/me", headers=auth, json={"password": password})


def test_delete_account(client: TestClient, fake_db: FakeDB, auth: dict) -> None:
    r = _delete(client, auth, "legaloo123")
    assert r.status_code == 204, r.text
    assert r.content == b""
    assert BUDI_ID not in fake_db.users

    # The old token is dead, and the email can't log in any more.
    assert client.get("/me", headers=auth).status_code == 401
    r = client.post(
        "/auth/login", json={"email": "budi@legaloo.id", "password": "legaloo123"}
    )
    assert r.status_code == 401
    # ...but it can be registered again as a fresh account.
    r = client.post(
        "/auth/register",
        json={
            "name": "Budi Santoso",
            "email": "budi@legaloo.id",
            "password": "legaloo123",
            "educationLevel": "SD",
        },
    )
    assert r.status_code == 201


def test_wrong_password_is_403_not_401(
    client: TestClient, fake_db: FakeDB, auth: dict
) -> None:
    r = _delete(client, auth, "salah1234")
    assert r.status_code == 403
    assert r.json() == {"detail": "Kata sandi salah", "field": "password"}
    assert BUDI_ID in fake_db.users


@pytest.mark.parametrize("body", [{"password": ""}, {"password": None}, {}])
def test_password_required(
    client: TestClient, fake_db: FakeDB, auth: dict, body: dict
) -> None:
    r = client.request("DELETE", "/me", headers=auth, json=body)
    assert r.status_code == 422
    assert r.json() == {"detail": "Kata sandi wajib diisi", "field": "password"}
    assert BUDI_ID in fake_db.users


def test_needs_login(client: TestClient, fake_db: FakeDB) -> None:
    r = client.request("DELETE", "/me", json={"password": "legaloo123"})
    assert r.status_code == 401


def test_works_without_jenjang(client: TestClient, fake_db: FakeDB, auth: dict) -> None:
    fake_db.users[BUDI_ID] = UserRow(
        BUDI_ID, "Budi Santoso", "budi@legaloo.id", BUDI_HASH, 10, "LEARNER", None
    )
    assert _delete(client, auth, "legaloo123").status_code == 204


def test_last_admin_cannot_delete(
    client: TestClient, fake_db: FakeDB, auth: dict
) -> None:
    fake_db.users[BUDI_ID] = UserRow(
        BUDI_ID, "Budi Santoso", "budi@legaloo.id", BUDI_HASH, 10, "ADMIN", "SD"
    )
    r = _delete(client, auth, "legaloo123")
    assert r.status_code == 409
    assert r.json()["detail"] == "Akun admin terakhir tidak bisa dihapus"
    assert BUDI_ID in fake_db.users

    # With a second admin it's allowed.
    other = "22222222-2222-4222-8222-222222222222"
    fake_db.users[other] = UserRow(other, "Admin", "a@legaloo.id", "!", 10, "ADMIN")
    assert _delete(client, auth, "legaloo123").status_code == 204
