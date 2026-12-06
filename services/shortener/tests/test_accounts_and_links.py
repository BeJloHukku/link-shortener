from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from helpers import (
    register_and_login,
    sql,
)

from shortener.links import application
from shortener.main import create_app

TARGET = "https://example.com/path?item=1#section"


@pytest.mark.docker
def test_owner_isolation_collisions_and_current_version(migrated_database, monkeypatch):
    app = create_app(public_base_url="http://short.test")
    alice_credentials = {"login": "alice", "password": "alice-passphrase"}
    with TestClient(app, base_url="http://short.test") as alice:
        login = register_and_login(alice, alice_credentials)
        token = login.cookies["session_id"]
        cookie = login.headers["set-cookie"]
        assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/api" in cookie
        stored = sql(
            migrated_database,
            "SELECT token_hash, password_hash FROM sessions JOIN users USING (user_id)",
        )
        assert stored[0][0] == sha256(token.encode()).digest()
        assert stored[0][1].startswith("$argon2id$")
        assert alice.post("/api/auth/register", json=alice_credentials).status_code == 409
        assert (
            alice.post(
                "/api/auth/login", json={**alice_credentials, "password": "wrong"}
            ).status_code
            == 401
        )
        assert (
            alice.post(
                "/api/auth/login", json={**alice_credentials, "login": "unknown"}
            ).status_code
            == 401
        )

        manual = alice.post("/api/links", json={"target_url": TARGET, "code": "manual"})
        assert manual.status_code == 201
        created = manual.json()
        assert created == {
            "id": created["id"],
            "code": "manual",
            "short_url": "http://short.test/manual",
            "target_url": TARGET,
        }

        candidates = iter(["manual", "auto1234"])
        with monkeypatch.context() as patch:
            patch.setattr(application, "token_urlsafe", lambda _bytes: next(candidates))
            auto = alice.post("/api/links", json={"target_url": TARGET})
        assert auto.status_code == 201
        assert auto.json()["code"] == "auto1234"

        # Each client has its own cookies and app lifespan on the shared database.
        bob_app = create_app(public_base_url="http://short.test")
        with TestClient(bob_app, base_url="http://short.test") as bob:
            bob_id = register_and_login(bob, {"login": "bob", "password": "bob-passphrase"}).json()[
                "id"
            ]
            assert bob.get("/api/links").json() == []
            collision = bob.post("/api/links", json={"target_url": TARGET, "code": "manual"})
            assert collision.status_code == 409
            assert collision.json()["error"] == "code_taken"
            bob_link = bob.post("/api/links", json={"target_url": TARGET, "code": "bob-link"})
            assert bob_link.status_code == 201
            assert bob.get("/api/links").json() == [bob_link.json()]
        assert bob_id != login.json()["id"]
        assert alice.get("/api/links").json() == [created, auto.json()]

        initial = sql(
            migrated_database,
            "SELECT version_no, target_url, click_count FROM link_versions WHERE link_id = :id",
            {"id": created["id"]},
        )
        assert initial == [(1, TARGET, 0)]
        sql(
            migrated_database,
            "INSERT INTO link_versions (link_id, version_no, target_url, created_at) "
            "VALUES (:id, 2, 'https://example.net', now())",
            {"id": created["id"]},
        )
        sql(migrated_database, "UPDATE links SET deleted_at = now() WHERE code = 'auto1234'")
        assert alice.get("/api/links").json() == [{**created, "target_url": "https://example.net"}]
        assert (
            alice.post("/api/links", json={"target_url": TARGET, "code": "auto1234"}).status_code
            == 409
        )

        with monkeypatch.context() as patch:
            patch.setattr(application, "token_urlsafe", lambda _bytes: "auto1234")
            assert alice.post("/api/links", json={"target_url": TARGET}).status_code == 503

        sql(migrated_database, "UPDATE sessions SET expires_at = now()")
        assert alice.get("/api/links").status_code == 401


@pytest.mark.docker
def test_validation_concurrent_code_claim_and_transaction_rollback(migrated_database):
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        register_and_login(client, {"login": "owner", "password": "owner-passphrase"})
        for body in (
            {"target_url": "javascript:alert(1)"},
            {"target_url": "https://bad^host"},
            {"target_url": "https://example.com:bad"},
            {"target_url": "https://256.256.256.256/"},
            {"target_url": "https://example.123/"},
            {"target_url": "https://example.com/%gh"},
            {"target_url": TARGET, "code": "../bad"},
            {"target_url": TARGET, "owner_id": 1},
        ):
            response = client.post("/api/links", json=body)
            assert response.status_code == 400
            assert response.json().keys() == {"error", "message"}

        invalid_json = client.post(
            "/api/links", content=b"{", headers={"content-type": "application/json"}
        )
        assert invalid_json.status_code == 400
        assert invalid_json.json()["error"] == "invalid_input"

        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [
                workers.submit(
                    client.post, "/api/links", json={"target_url": TARGET, "code": "race"}
                )
                for _ in range(2)
            ]
            assert sorted(future.result().status_code for future in futures) == [201, 409]
        assert sql(migrated_database, "SELECT count(*) FROM link_versions") == [(1,)]

        sql(
            migrated_database,
            "ALTER TABLE link_versions ADD CHECK (target_url <> 'https://failure.example')",
        )
        response = client.post(
            "/api/links", json={"target_url": "https://failure.example", "code": "rollback"}
        )
        assert response.status_code == 500
        assert response.json() == {"error": "internal_error", "message": "Internal Server Error"}
        assert sql(migrated_database, "SELECT code FROM links ORDER BY link_id") == [("race",)]
        assert (
            client.post("/api/links", json={"target_url": TARGET, "code": "rollback"}).status_code
            == 201
        )


@pytest.mark.parametrize("target_url", ["http://127.0.0.1:8080/a%20b", "https://[::1]/path"])
def test_accepts_valid_ip_urls(target_url):
    application.validate_target_url(target_url)
