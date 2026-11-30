import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from app.features.users import service as crud
from app.features.users.models import UserCreate
from tests.utils.utils import random_email, random_lower_string

SIGNUP = f"{settings.API_V1_STR}/users/signup"


def _signup(client: TestClient, invite: str | None = None) -> int:
    body = {"email": random_email(), "password": random_lower_string()}
    if invite is not None:
        body["invite"] = invite
    return client.post(SIGNUP, json=body).status_code


@pytest.fixture
def existing_user(db: Session) -> None:
    crud.create_user(
        session=db,
        user_create=UserCreate(email=random_email(), password=random_lower_string()),
    )


def test_first_account_is_allowed_while_closed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SIGNUP", "closed")
    assert client.get(f"{settings.API_V1_STR}/users/signup-mode").json() == {
        "mode": "open"
    }
    assert _signup(client) == 200


def test_closed_refuses_after_first_account(
    client: TestClient, existing_user: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SIGNUP", "closed")
    assert client.get(f"{settings.API_V1_STR}/users/signup-mode").json() == {
        "mode": "closed"
    }
    assert _signup(client) == 403


def test_invite_mode_needs_a_valid_invite(
    client: TestClient,
    existing_user: None,
    normal_user_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SIGNUP", "invite")
    assert _signup(client) == 403
    assert _signup(client, invite="not-a-token") == 403

    r = client.post(
        f"{settings.API_V1_STR}/users/invite", headers=normal_user_token_headers
    )
    assert r.status_code == 200
    assert _signup(client, invite=r.json()["token"]) == 200


def test_invite_token_is_not_a_login_token(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    token = client.post(
        f"{settings.API_V1_STR}/users/invite", headers=normal_user_token_headers
    ).json()["token"]
    r = client.get(
        f"{settings.API_V1_STR}/users/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code in (401, 403)


def test_open_mode_needs_no_invite(
    client: TestClient, existing_user: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SIGNUP", "open")
    assert _signup(client) == 200
