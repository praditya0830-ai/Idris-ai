"""29 Dec 2026 (login queue): delete a saved design and delete the account. SQLite + a test-key JWT, no real keys."""
from __future__ import annotations

import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

import accounts
import http_ext
from tests.test_accounts_l5 import ENV_VARS


@pytest.fixture()
def env(monkeypatch, tmp_path):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    monkeypatch.setenv("IDRIS_DATABASE_URL", f"sqlite:///{tmp_path}/accounts.db")
    monkeypatch.setenv("CLERK_ISSUER", "https://test.clerk.local")
    monkeypatch.setenv("CLERK_JWT_KEY", pub)
    def login(sub):
        now = int(time.time())
        tok = jwt.encode({"sub": sub, "email": sub + "@example.com", "iss": "https://test.clerk.local", "iat": now, "exp": now + 600}, priv, algorithm="RS256")
        http_ext.set_request_headers({"Authorization": f"Bearer {tok}"})
    yield login
    http_ext.set_request_headers({})


def test_delete_a_saved_design_only_for_its_owner(env):
    env("user_a")
    assert http_ext.known_post("/v1/account/designs/delete") and http_ext.known_post("/v1/account/delete")
    code, saved = http_ext.handle_post("/v1/account/designs", {"name": "Bracket", "payload": {"x": 1}})
    did = saved["design"]["id"]
    env("user_b")
    code, body = http_ext.handle_post("/v1/account/designs/delete", {"id": did})
    assert code == 404 and body["success"] is False
    env("user_a")
    code, body = http_ext.handle_post("/v1/account/designs/delete", {"id": did})
    assert code == 200 and body["deleted"] == did
    code, got = http_ext.handle_get("/v1/account/designs")
    assert code == 200 and got["designs"] == []
    code, body = http_ext.handle_post("/v1/account/designs/delete", {})
    assert code == 400


def test_delete_account_needs_the_confirmation_and_removes_everything(env):
    env("user_c")
    for n in ("One", "Two"):
        http_ext.handle_post("/v1/account/designs", {"name": n, "payload": {"n": n}})
    code, body = http_ext.handle_post("/v1/account/delete", {})
    assert code == 400 and "DELETE" in body["error"]
    code, got = http_ext.handle_get("/v1/account/designs")
    assert len(got["designs"]) == 2
    code, body = http_ext.handle_post("/v1/account/delete", {"confirm": "DELETE"})
    assert code == 200 and body["deleted_account"] == "user_c" and body["deleted_designs"] == 2 and "Clerk" in body["note"]
    with accounts._connection() as conn:
        assert accounts._fetchone(conn, "SELECT id FROM users WHERE id = ?", ("user_c",)) is None
        assert accounts._fetchone(conn, "SELECT COUNT(*) AS n FROM designs WHERE user_id = ?", ("user_c",))["n"] == 0


def test_without_a_token_nothing_is_deleted(env):
    env("user_d")
    http_ext.handle_post("/v1/account/designs", {"name": "Keep", "payload": {}})
    http_ext.set_request_headers({})
    code, _ = http_ext.handle_post("/v1/account/delete", {"confirm": "DELETE"})
    assert code == 401
