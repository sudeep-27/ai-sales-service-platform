"""Authentication: login, logout, sessions, registration, password reset, CSRF, rate limits."""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select, update

from app.engagement.models import OutboxMessage
from app.identity.models import User
from tests.fixtures import PASSWORD, World

pytestmark = pytest.mark.db


async def test_login_sets_secure_session_cookie(world: World) -> None:
    client = world.anonymous()
    response = await client.post(
        "/api/v1/auth/login", json={"email": world.emails["sales"], "password": PASSWORD}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["role"] == "sales_executive"
    assert "quotation:write" in body["permissions"]
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert PASSWORD not in response.text

    me = await client.get("/api/v1/auth/me")
    assert me.json()["email"] == world.emails["sales"]


@pytest.mark.parametrize(
    ("email", "password"),
    [("sales@test.example", "wrong-password-123"), ("nobody@test.example", PASSWORD)],
)
async def test_invalid_login_is_generic(world: World, email: str, password: str) -> None:
    response = await world.anonymous().post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )

    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"
    assert response.json()["detail"] == "Incorrect email or password."  # same for unknown email
    assert "set-cookie" not in response.headers


async def test_deactivated_user_cannot_login(world: World) -> None:
    async with world.app.state.db.session_factory() as s, s.begin():
        await s.execute(update(User).where(User.id == world.users["tech"]).values(is_active=False))
    response = await world.anonymous().post(
        "/api/v1/auth/login", json={"email": world.emails["tech"], "password": PASSWORD}
    )
    assert response.status_code == 401


async def test_logout_revokes_the_session_server_side(world: World) -> None:
    client = await world.login("sales")
    stolen_cookie = client.cookies.get(world.settings.session_cookie_name)
    assert stolen_cookie is not None

    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    replay = world.anonymous()
    replay.cookies.set(world.settings.session_cookie_name, stolen_cookie)
    assert (await replay.get("/api/v1/auth/me")).status_code == 401


async def test_tampered_or_missing_cookie_is_rejected(world: World) -> None:
    client = world.anonymous()
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    client.cookies.set(world.settings.session_cookie_name, "A" * 43)
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_invalid_login_payloads(world: World) -> None:
    client = world.anonymous()
    missing = await client.post("/api/v1/auth/login", json={"email": "a@test.example"})
    assert missing.status_code == 422
    assert {e["field"] for e in missing.json()["errors"]} == {"password"}
    bad_email = await client.post(
        "/api/v1/auth/login", json={"email": "not-an-email", "password": "x"}
    )
    assert bad_email.status_code == 422
    oversized = await client.post(
        "/api/v1/auth/login", json={"email": "a@test.example", "password": "x" * 500}
    )
    assert oversized.status_code == 422


class TestRegistration:
    async def test_customer_can_register(self, world: World) -> None:
        client = world.anonymous()
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "new@test.example",
                "full_name": "New Person",
                "password": "Brand-New-Secret-77",
                "phone": "98450 99999",
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["role"] == "customer"
        assert response.json()["customer_id"] is not None
        assert (await client.get("/api/v1/auth/me")).status_code == 200

    async def test_cannot_self_assign_a_role(self, world: World) -> None:
        response = await world.anonymous().post(
            "/api/v1/auth/register",
            json={
                "email": "evil@test.example",
                "full_name": "Evil",
                "password": "Brand-New-Secret-77",
                "role": "admin",
            },
        )
        assert response.status_code == 422
        assert any(e["field"] == "role" for e in response.json()["errors"])

    async def test_weak_password_rejected(self, world: World) -> None:
        response = await world.anonymous().post(
            "/api/v1/auth/register",
            json={"email": "w@test.example", "full_name": "Weak", "password": "password123"},
        )
        assert response.status_code == 422
        assert response.json()["code"] == "WEAK_PASSWORD"

    async def test_duplicate_email_rejected(self, world: World) -> None:
        response = await world.anonymous().post(
            "/api/v1/auth/register",
            json={
                "email": world.emails["cust_a"].upper(),
                "full_name": "Dup",
                "password": "Brand-New-Secret-77",
            },
        )
        assert response.status_code == 409
        assert response.json()["code"] == "EMAIL_TAKEN"

    async def test_existing_customer_record_is_not_silently_linked(self, world: World) -> None:
        admin = await world.login("admin")
        await admin.post("/api/v1/customers", json={"full_name": "Walk In", "phone": "9845011111"})
        response = await world.anonymous().post(
            "/api/v1/auth/register",
            json={
                "email": "walkin@test.example",
                "full_name": "Walk In",
                "password": "Brand-New-Secret-77",
                "phone": "9845011111",
            },
        )
        assert response.status_code == 409
        assert response.json()["code"] == "ACCOUNT_LINK_REQUIRED"


class TestPasswordReset:
    async def _reset_token(self, world: World) -> str:
        async with world.app.state.db.session_factory() as s:
            message = (
                await s.execute(
                    select(OutboxMessage).where(OutboxMessage.template == "password_reset")
                )
            ).scalar_one()
        match = re.search(r"token=([A-Za-z0-9_-]+)", message.payload["reset_url"])
        assert match
        return match.group(1)

    async def test_full_reset_flow(self, world: World) -> None:
        signed_in = await world.login("cust_a")
        anon = world.anonymous()
        forgot = await anon.post(
            "/api/v1/auth/password/forgot", json={"email": world.emails["cust_a"]}
        )
        assert forgot.status_code == 202
        token = await self._reset_token(world)

        reset = await anon.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "password": "Fresh-Secret-Value-42"},
        )
        assert reset.status_code == 204
        # All existing sessions are revoked after a reset.
        assert (await signed_in.get("/api/v1/auth/me")).status_code == 401
        old = await anon.post(
            "/api/v1/auth/login", json={"email": world.emails["cust_a"], "password": PASSWORD}
        )
        assert old.status_code == 401
        await world.login("cust_a", password="Fresh-Secret-Value-42")
        # Tokens are single-use.
        again = await anon.post(
            "/api/v1/auth/password/reset", json={"token": token, "password": "Another-Secret-55"}
        )
        assert again.status_code == 422
        assert again.json()["code"] == "INVALID_RESET_TOKEN"

    async def test_unknown_email_gives_same_response_and_sends_nothing(self, world: World) -> None:
        response = await world.anonymous().post(
            "/api/v1/auth/password/forgot", json={"email": "ghost@test.example"}
        )
        assert response.status_code == 202
        async with world.app.state.db.session_factory() as s:
            assert (await s.execute(select(OutboxMessage))).first() is None

    async def test_garbage_token_rejected(self, world: World) -> None:
        response = await world.anonymous().post(
            "/api/v1/auth/password/reset",
            json={"token": "x" * 43, "password": "Fresh-Secret-Value-42"},
        )
        assert response.status_code == 422


class TestCsrf:
    async def test_state_change_without_custom_header_is_blocked(self, world: World) -> None:
        client = world.anonymous()
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": world.emails["sales"], "password": PASSWORD},
            headers={"X-Requested-With": ""},
        )
        assert response.status_code == 403
        assert response.json()["code"] == "CSRF_FAILED"

    async def test_foreign_origin_is_blocked(self, world: World) -> None:
        client = await world.login("admin")
        response = await client.post(
            "/api/v1/customers",
            json={"full_name": "X Y", "phone": "9845022222"},
            headers={"Origin": "https://evil.example"},
        )
        assert response.status_code == 403


async def test_login_is_rate_limited(make_world) -> None:  # type: ignore[no-untyped-def]
    world: World = await make_world(login_attempts_per_window=3)
    try:
        client = world.anonymous()
        for _ in range(3):
            r = await client.post(
                "/api/v1/auth/login",
                json={"email": world.emails["sales"], "password": "wrong-pass-123"},
            )
            assert r.status_code == 401
        blocked = await client.post(
            "/api/v1/auth/login", json={"email": world.emails["sales"], "password": PASSWORD}
        )
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "RATE_LIMITED"
        assert int(blocked.headers["retry-after"]) > 0
    finally:
        for c in world.clients:
            await c.aclose()
        await world.app.state.db.dispose()
