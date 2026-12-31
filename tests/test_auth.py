import asyncio

import pytest
from fastapi import HTTPException

from app.auth import (
    get_current_principal,
    issue_access_token,
    require_roles,
    verify_access_token,
)


def set_secret(monkeypatch):
    monkeypatch.setenv("POKERPLAY_AUTH_SECRET", "test-only-secret-with-at-least-32-bytes")


def test_signed_token_round_trip(monkeypatch):
    set_secret(monkeypatch)
    token = issue_access_token("player-123", "player", now=1_000)
    principal = verify_access_token(token, now=1_100)
    assert principal.user_id == "player-123"
    assert principal.role == "player"
    assert principal.expires_at == 4_600


def test_token_rejects_expired(monkeypatch):
    set_secret(monkeypatch)
    token = issue_access_token("owner-1", "owner", now=1_000, expires_in=60)
    with pytest.raises(HTTPException) as error:
        verify_access_token(token, now=1_060)
    assert error.value.status_code == 401


def test_token_rejects_tampering(monkeypatch):
    set_secret(monkeypatch)
    token = issue_access_token("owner-1", "owner", now=1_000)
    body, signature = token.split(".", 1)
    changed = body[:-1] + ("A" if body[-1] != "A" else "B")
    with pytest.raises(HTTPException) as error:
        verify_access_token(changed + "." + signature, now=1_100)
    assert error.value.status_code == 401


def test_token_fails_closed_without_strong_secret(monkeypatch):
    monkeypatch.delenv("POKERPLAY_AUTH_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="POKERPLAY_AUTH_SECRET"):
        issue_access_token("player-1", "player")


def test_role_guard_denies_player_from_owner_action(monkeypatch):
    set_secret(monkeypatch)
    token = issue_access_token("player-1", "player", now=1_000)
    principal = verify_access_token(token, now=1_100)
    dependency = require_roles("owner", "master_owner")

    async def run():
        return await dependency(principal)

    with pytest.raises(HTTPException) as error:
        asyncio.run(run())
    assert error.value.status_code == 403


def test_role_guard_allows_master_owner(monkeypatch):
    set_secret(monkeypatch)
    token = issue_access_token("master-1", "master_owner", now=1_000)
    principal = verify_access_token(token, now=1_100)
    dependency = require_roles("master_owner")

    async def run():
        return await dependency(principal)

    assert asyncio.run(run()) == principal


@pytest.mark.parametrize("role", ["root", "admin", "", None])
def test_token_issuer_rejects_unrecognized_roles(monkeypatch, role):
    set_secret(monkeypatch)
    with pytest.raises(ValueError, match="role"):
        issue_access_token("user-1", role)
