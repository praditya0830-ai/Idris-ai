"""IDRIS Trace + Witness (#20): history, diff, branch/merge, and review links that open one version only."""
from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

import accounts
import http_ext
import trace_store as T
from tests.test_accounts_l5 import ENV_VARS


@pytest.fixture()
def env(monkeypatch, tmp_path):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    monkeypatch.setenv("IDRIS_DATABASE_URL", f"sqlite:///{tmp_path}/acc.db")
    monkeypatch.setenv("CLERK_ISSUER", "https://test.clerk.local")
    monkeypatch.setenv("CLERK_JWT_KEY", pub)

    def as_user(sub):
        now = int(time.time())
        tok = jwt.encode({"sub": sub, "email": f"{sub}@x.com", "iss": "https://test.clerk.local", "iat": now,
                          "exp": now + 600}, priv, algorithm="RS256")
        http_ext.set_request_headers({"Authorization": f"Bearer {tok}"})
    yield as_user
    http_ext.set_request_headers({})


def _save(payload, did=None, name="Gearbox"):
    body = {"name": name, "payload": payload}
    if did:
        body["id"] = did
    code, out = http_ext.handle_post("/v1/account/designs", body)
    assert code == 200, out
    return out["design"]


def test_every_save_is_a_version_and_diff_names_the_changes(env):
    env("u1")
    d = _save({"gear": {"module": 2.0, "teeth": 17}, "verdict": "PASS"})
    _save({"gear": {"module": 2.5, "teeth": 17}, "material": "AMS6265", "verdict": "FAIL"}, d["id"])
    code, h = http_ext.handle_get(f"/v1/account/designs/{d['id']}/versions")
    assert code == 200 and [v["version"] for v in h["versions"]] == [1, 2]
    assert [v["verdict"] for v in h["versions"]] == ["PASS", "FAIL"]
    code, df = http_ext.handle_get(f"/v1/account/designs/{d['id']}/diff?a=1&b=2")
    assert code == 200
    assert df["diff"]["changed"]["gear.module"] == {"from": 2.0, "to": 2.5}
    assert df["diff"]["added"] == {"material": "AMS6265"}
    assert df["verdict"] == {"a": "PASS", "b": "FAIL"}


def test_history_of_another_users_design_is_not_found(env):
    env("u1")
    d = _save({"a": 1})
    env("u2")
    assert http_ext.handle_get(f"/v1/account/designs/{d['id']}/versions")[0] == 404
    assert http_ext.handle_get(f"/v1/account/designs/{d['id']}/diff?a=1")[0] == 404


def test_branch_and_merge_without_conflict(env):
    env("u1")
    main = _save({"gear": {"module": 2.0, "teeth": 17}, "housing": {"wall": 4}})
    code, br = http_ext.handle_post("/v1/account/designs/branch", {"design_id": main["id"], "name": "thin wall"})
    assert code == 200 and br["branched_from"] == {"design_id": main["id"], "version": 1}
    bid = br["design"]["id"]
    _save({"gear": {"module": 2.0, "teeth": 17}, "housing": {"wall": 3}}, bid, "thin wall")      # branch edits wall
    _save({"gear": {"module": 2.5, "teeth": 17}, "housing": {"wall": 4}}, main["id"])           # main edits module
    code, m = http_ext.handle_post("/v1/account/designs/merge", {"target_id": main["id"], "source_id": bid,
                                                                 "apply": True})
    assert code == 200 and m["applied"] is True and m["conflicts"] == []
    assert m["merged"] == {"gear": {"module": 2.5, "teeth": 17}, "housing": {"wall": 3}}
    assert m["version"] == 3


def test_merge_conflict_is_reported_and_not_applied(env):
    env("u1")
    main = _save({"housing": {"wall": 4}})
    bid = http_ext.handle_post("/v1/account/designs/branch", {"design_id": main["id"]})[1]["design"]["id"]
    _save({"housing": {"wall": 3}}, bid)
    _save({"housing": {"wall": 5}}, main["id"])
    code, m = http_ext.handle_post("/v1/account/designs/merge", {"target_id": main["id"], "source_id": bid,
                                                                 "apply": True})
    assert code == 409 and m["applied"] is False
    assert m["conflicts"] == [{"path": "housing.wall", "base": 4, "ours": 5, "theirs": 3}]


def test_review_link_opens_one_version_only_and_leaks_nothing_else(env):
    env("u1")
    d = _save({"secret_v1": "x", "verdict": "PASS"})
    _save({"secret_v2": "y", "verdict": "PASS"}, d["id"])
    other = _save({"other_project": "z"}, name="Other")
    code, out = http_ext.handle_post("/v1/account/reviews", {"design_id": d["id"], "version": 1})
    assert code == 200
    tok = out["link"]["token"]
    assert len(tok) >= 40
    http_ext.set_request_headers({})                                   # the reviewer is not signed in
    code, rv = http_ext.handle_get(f"/v1/review/{tok}")
    assert code == 200 and rv["review"]["payload"] == {"secret_v1": "x", "verdict": "PASS"}
    text = str(rv)
    assert "secret_v2" not in text and "other_project" not in text and "u1" not in text
    assert rv["review"]["read_only"] is True
    # a wrong token answers exactly like a missing one
    assert http_ext.handle_get(f"/v1/review/{tok[:-2]}xx")[0] == 404
    # the token is never stored in clear
    with accounts._connection() as conn:
        rows = accounts._fetchall(conn, "SELECT token_hash FROM review_links")
    assert all(r["token_hash"] != tok for r in rows)
    assert other["id"]


def test_only_the_owner_revokes_and_a_revoked_link_is_gone(env):
    env("u1")
    d = _save({"a": 1})
    tok = http_ext.handle_post("/v1/account/reviews", {"design_id": d["id"]})[1]["link"]["token"]
    env("u2")
    assert http_ext.handle_post("/v1/account/reviews/revoke", {"token": tok})[0] == 404
    assert http_ext.handle_post("/v1/account/reviews", {"design_id": d["id"]})[0] == 404   # not u2's design
    env("u1")
    assert http_ext.handle_post("/v1/account/reviews/revoke", {"token": tok})[0] == 200
    assert http_ext.handle_get(f"/v1/review/{tok}")[0] == 404


def test_comments_only_on_comment_links(env):
    env("u1")
    d = _save({"a": 1})
    view = http_ext.handle_post("/v1/account/reviews", {"design_id": d["id"], "permission": "view"})[1]["link"]["token"]
    com = http_ext.handle_post("/v1/account/reviews", {"design_id": d["id"], "permission": "comment"})[1]["link"]["token"]
    http_ext.set_request_headers({})
    assert http_ext.handle_post("/v1/review/comment", {"token": view, "text": "hi"})[0] == 403
    code, c = http_ext.handle_post("/v1/review/comment", {"token": com, "author": "Partner A",
                                                          "text": "Wall at the boss looks thin"})
    assert code == 200
    rv = http_ext.handle_get(f"/v1/review/{com}")[1]["review"]
    assert rv["comments"][0]["author"] == "Partner A"
    assert http_ext.handle_post("/v1/review/comment", {"token": com, "text": "x" * 3000})[0] == 400


def test_expired_link_is_gone(env, monkeypatch):
    env("u1")
    d = _save({"a": 1})
    tok = http_ext.handle_post("/v1/account/reviews", {"design_id": d["id"], "expires_days": 1})[1]["link"]["token"]
    with accounts._connection() as conn:
        accounts._run(conn, "UPDATE review_links SET expires_at = ?", ("2000-01-01T00:00:00Z",))
    assert http_ext.handle_get(f"/v1/review/{tok}")[0] == 404


def test_merge3_unit():
    m = T.merge3({"a": 1, "b": 1}, {"a": 2, "b": 1}, {"a": 1, "b": 3, "c": 4})
    assert m["merged"] == {"a": 2, "b": 3, "c": 4} and m["conflicts"] == []


def test_inert_without_environment(monkeypatch):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    assert http_ext.handle_get("/v1/review/abc")[0] == 503
    assert http_ext.handle_post("/v1/account/reviews", {"design_id": "x"})[0] == 503
