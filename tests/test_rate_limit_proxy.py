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
           if k not in ("RENDER", "RENDER_SERVICE_ID", "RENDER_EXTERNAL_URL", "TRUSTED_PROXY_HOPS")}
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


def post_chat(port, xff=None, source_address=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15, source_address=source_address)
    headers = {"Content-Type": "application/json"}
    if xff is not None:
        headers["X-Forwarded-For"] = xff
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


def test_two_clients_behind_different_proxy_addresses_are_counted_separately():
    with running_server(RENDER="true") as port:      # Render default: one trusted proxy hop
        # The left part is the raw header an attacker can change; Render appends the real address at the right.
        first = [post_chat(port, xff=f"10.0.0.{i + 1}, 203.0.113.7") for i in range(15)]
        assert first[:12] == [400] * 12, first
        assert first[12:] == [429] * 3, first
        assert post_chat(port, xff="203.0.113.7") == 429
        # A second client reaches Render through a different proxy address, so it has its own bucket.
        assert post_chat(port, xff="192.0.2.9, 203.0.113.8") == 400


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
