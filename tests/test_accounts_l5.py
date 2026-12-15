"""L5 of 15 Dec 2026: accounts stage 1 (Neon Postgres in production, Clerk sign-in).

No real keys: CI uses SQLite and a JWT made with a test RSA key. Without environment variables the module is
inert (enabled false, account routes 503, no database touched). The secret key is never returned by config.
"""
from __future__ import annotations

import json
import time
import uuid

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

import account_ext
import accounts
import http_ext

ENV_VARS = ("IDRIS_DATABASE_URL", "DATABASE_URL", "NEON_DATABASE_URL", "POSTGRES_URL",
            "CLERK_ISSUER", "CLERK_FRONTEND_API", "CLERK_JWKS_URL", "CLERK_JWT_KEY", "CLERK_PUBLIC_KEY",
            "CLERK_PUBLISHABLE_KEY", "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", "CLERK_SECRET_KEY",
            "CLERK_AUTHORIZED_PARTIES", "CLERK_AUTHORIZED_PARTY")


@pytest.fixture()
def clean_env(monkeypatch):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    http_ext.set_request_headers({})
    return monkeypatch


@pytest.fixture()
def rsa_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return priv, pub


def _token(priv, sub="user_1", email="a@example.com", iss="https://test.clerk.local", exp_delta=600):
    now = int(time.time())
    return jwt.encode({"sub": sub, "email": email, "iss": iss, "iat": now, "exp": now + exp_delta},
                      priv, algorithm="RS256")


def test_without_environment_variables_accounts_are_inert(clean_env, tmp_path):
    clean_env.setenv("CLERK_SECRET_KEY", "sk_test_secret_must_not_leak")
    assert accounts.is_enabled() is False
    code, cfg = http_ext.handle_get("/v1/account/config")
    assert code == 200 and cfg["enabled"] is False and cfg["publishable_key"] is None
    assert "secret_must_not_leak" not in json.dumps(cfg)
    code, body = http_ext.handle_post("/v1/account/designs", {"name": "x", "payload": {"a": 1}})
    assert code == 503 and body["enabled"] is False
    code, body = http_ext.handle_get("/v1/account")
    assert code == 503 and body["enabled"] is False
    assert not list(tmp_path.iterdir())


def test_sqlite_and_test_jwt_cover_account_and_designs(clean_env, tmp_path, rsa_key):
    priv, pub = rsa_key
    clean_env.setenv("IDRIS_DATABASE_URL", f"sqlite:///{tmp_path}/accounts.db")
    clean_env.setenv("CLERK_ISSUER", "https://test.clerk.local")
    clean_env.setenv("CLERK_JWT_KEY", pub)
    clean_env.setenv("CLERK_SECRET_KEY", "sk_test_secret_must_not_leak")
    clean_env.setenv("CLERK_PUBLISHABLE_KEY", "pk_test_ZXhhbXBsZS5jbGVyay5hY2NvdW50cy5kZXYk")
    assert accounts.is_enabled() is True

    code, cfg = account_ext.handle_get("/v1/account/config")
    assert code == 200 and cfg["enabled"] is True and cfg["auth"] == "clerk" and cfg["database"] == "sqlite"
    assert cfg["publishable_key"].startswith("pk_test_")
    assert "secret_must_not_leak" not in json.dumps(cfg)

    http_ext.set_request_headers({})
    code, body = account_ext.handle_get("/v1/account")
    assert code == 401 and body["success"] is False

    token = _token(priv)
    http_ext.set_request_headers({"Authorization": f"Bearer {token}"})
    code, body = http_ext.handle_get("/v1/account")
    assert code == 200 and body["user"]["id"] == "user_1" and body["user"]["email"] == "a@example.com"

    code, saved = http_ext.handle_post("/v1/account/designs",
                                       {"name": "Bracket", "payload": {"brief": "bracket", "steps": [1]}})
    assert code == 200 and saved["success"] is True
    did = saved["design"]["id"]
    assert did.startswith("dsg_")
    code, got = http_ext.handle_get("/v1/account/designs")
    assert code == 200 and [d["id"] for d in got["designs"]] == [did]
    assert got["designs"][0]["payload"]["brief"] == "bracket"
    code, one = http_ext.handle_get(f"/v1/account/designs/{did}")
    assert code == 200 and one["design"]["name"] == "Bracket"

    # another user does not see or overwrite the first user's design
    http_ext.set_request_headers({"Authorization": f"Bearer {_token(priv, sub='user_2', email='b@example.com')}"})
    code, other = http_ext.handle_get("/v1/account/designs")
    assert code == 200 and other["designs"] == []
    code, body = http_ext.handle_get(f"/v1/account/designs/{did}")
    assert code == 404
    code, body = http_ext.handle_post("/v1/account/designs", {"id": did, "name": "hijack", "payload": {}})
    assert code == 403


def test_expired_or_wrongly_signed_tokens_are_rejected(clean_env, tmp_path, rsa_key):
    priv, pub = rsa_key
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_priv = other_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()).decode()
    clean_env.setenv("IDRIS_DATABASE_URL", f"sqlite:///{tmp_path}/accounts.db")
    clean_env.setenv("CLERK_ISSUER", "https://test.clerk.local")
    clean_env.setenv("CLERK_JWT_KEY", pub)
    for t in (_token(priv, exp_delta=-10), _token(other_priv)):
        http_ext.set_request_headers({"Authorization": f"Bearer {t}"})
        code, body = account_ext.handle_get("/v1/account")
        assert code == 401, body


def test_a_token_without_exp_is_rejected(clean_env, tmp_path, rsa_key):
    priv, pub = rsa_key
    clean_env.setenv("IDRIS_DATABASE_URL", f"sqlite:///{tmp_path}/accounts.db")
    clean_env.setenv("CLERK_ISSUER", "https://test.clerk.local")
    clean_env.setenv("CLERK_JWT_KEY", pub)
    raw = jwt.encode({"sub": "user_1", "email": "a@example.com", "iss": "https://test.clerk.local",
                      "iat": int(time.time())}, priv, algorithm="RS256")
    http_ext.set_request_headers({"Authorization": f"Bearer {raw}"})
    code, body = account_ext.handle_get("/v1/account")
    assert code == 401, body
