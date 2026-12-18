"""F6 of 16 Dec 2026 (T5): the per-IP /chat rate limit cannot be bypassed with a forged X-Forwarded-For.

A local server is used; no provider is called (an empty /chat message stops before the AI layer).
"""
import contextlib
import http.client
import json
import os
import socket
import subprocess
import sys
import time

import llm

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def running_server(**extra_env):
    port = free_port()
    env = {k: v for k, v in os.environ.items()
           if k not in ("RENDER", "RENDER_SERVICE_ID", "RENDER_EXTERNAL_URL", "TRUSTED_PROXY_HOPS", "CLIENT_IP_HEADER")}
    for name in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "NVIDIA_API_KEY",
                 "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "MOONSHOT_API_KEY"):
        env[name] = ""
    env.update(PORT=str(port), IDRIS_LLM_PER_MIN="12", IDRIS_LLM_RETRY_SLEEP="0.05")
    env.update({k: str(v) for k, v in extra_env.items()})
    proc = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 30
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"main.py exited with {proc.returncode} before it answered on port {port}")
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                conn.request("GET", "/chat/providers")
                r = conn.getresponse()
                r.read()
                conn.close()
                if r.status == 200:
                    break
            except OSError:
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError(f"main.py did not answer on port {port} within 30 s")
        yield port
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def post_chat(port, xff=None, source_address=None, extra_headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15, source_address=source_address)
    headers = {"Content-Type": "application/json"}
    if xff is not None:
        headers["X-Forwarded-For"] = xff
    if extra_headers:
        headers.update(extra_headers)
    body = json.dumps({"message": ""}).encode()
    try:
        conn.request("POST", "/chat", body=body, headers=headers)
        r = conn.getresponse()
        r.read()
        return r.status
    finally:
        conn.close()


def test_fifteen_requests_with_random_xff_from_one_client_still_hit_429():
    with running_server() as port:
        statuses = [post_chat(port, xff=f"198.51.100.{i + 1}") for i in range(15)]
    assert statuses[:12] == [400] * 12, statuses
    assert statuses[12:] == [429] * 3, statuses


def test_render_cloudflare_shape_counts_clients_separately():
    # G2: client -> Cloudflare -> Render proxy -> app. Both clients share
    # the same Cloudflare edge IP (right-hand XFF entry); only
    # True-Client-IP tells them apart, so they must not share a bucket.
    cf_ip = "203.0.113.7"
    first_headers = {"True-Client-IP": "198.51.100.1"}
    with running_server(RENDER="true") as port:
        first = [
            post_chat(port, xff=f"10.0.0.{i + 1}, {cf_ip}", extra_headers=first_headers)
            for i in range(15)
        ]
        assert first[:12] == [400] * 12, first
        assert first[12:] == [429] * 3, first
        # Same True-Client-IP with a random XFF left side: still limited.
        assert post_chat(port, xff=f"10.9.8.7, {cf_ip}", extra_headers=first_headers) == 429
        # A different client behind the same Cloudflare IP has its own bucket.
        second_headers = {"True-Client-IP": "198.51.100.2"}
        assert post_chat(port, xff=f"10.0.0.99, {cf_ip}", extra_headers=second_headers) == 400


def test_two_real_socket_clients_are_counted_separately_when_no_proxy_is_trusted():
    with running_server() as port:
        first = [post_chat(port, xff="198.51.100.1", source_address=("127.0.0.2", 0)) for _ in range(12)]
        second = post_chat(port, xff="198.51.100.2", source_address=("127.0.0.3", 0))
    assert first == [400] * 12, first
    assert second == 400, second


def test_client_ip_takes_the_rightmost_trusted_hop_and_falls_back_to_socket(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    assert llm.client_ip({"X-Forwarded-For": "203.0.113.99, 198.51.100.4"}, ("10.0.0.1", 1)) == "198.51.100.4"
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")
    assert llm.client_ip({"X-Forwarded-For": "1.2.3.4, 198.51.100.4, 10.0.0.2"}, ("10.0.0.1", 1)) == "198.51.100.4"
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    assert llm.client_ip({"X-Forwarded-For": "garbage"}, ("10.0.0.1", 1)) == "10.0.0.1"
    assert llm.client_ip({}, ("10.0.0.1", 1)) == "10.0.0.1"


def test_client_ip_cloudflare_headers_and_render_fallback(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.delenv("CLIENT_IP_HEADER", raising=False)
    peer = ("127.0.0.1", 12345)
    xff = {"X-Forwarded-For": "198.51.100.3, 203.0.113.7"}
    # True-Client-IP wins over CF-Connecting-IP and X-Forwarded-For.
    headers = {"True-Client-IP": "198.51.100.1", "CF-Connecting-IP": "198.51.100.9", **xff}
    assert llm.client_ip(headers, peer) == "198.51.100.1"
    # CF-Connecting-IP is the fallback Cloudflare header.
    headers = {"CF-Connecting-IP": "198.51.100.2", **xff}
    assert llm.client_ip(headers, peer) == "198.51.100.2"
    # No Cloudflare headers: XFF with the Render default of 2 hops.
    assert llm.client_ip(xff, peer) == "198.51.100.3"
    # A malformed True-Client-IP is ignored; XFF fallback still applies.
    headers = {"True-Client-IP": "not-an-ip", "X-Forwarded-For": "198.51.100.4, 203.0.113.7"}
    assert llm.client_ip(headers, peer) == "198.51.100.4"
