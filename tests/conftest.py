import functools
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from collections.abc import Callable, Generator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

# Safe defaults so unit tests can import modules without local secrets or .env.
os.environ.setdefault("MYSQL_PORT", "3306")
os.environ.setdefault("GROQ_API_KEY", "gsk_test_dummy")


class FakeLLM:
    """Minimal async LLM stub compatible with ChatGroq.bind_tools()."""

    def __init__(self, handler: Callable) -> None:
        self._handler = handler
        self.recorded_calls: list[list] = []

    async def ainvoke(self, messages: list):
        self.recorded_calls.append(list(messages))
        return await self._handler(messages, len(self.recorded_calls))


@pytest.fixture
def fake_llm_factory() -> Callable[[Callable], FakeLLM]:
    """Return a factory that constructs FakeLLM instances."""

    def _make(handler: Callable) -> FakeLLM:
        return FakeLLM(handler)

    return _make


@pytest.fixture
def temp_customer() -> Generator[tuple[dict, str, str], None, None]:
    """Create a temporary MySQL customer and delete related rows on teardown.

    Yields (customer_dict, plaintext_password, email).
    """
    from app.database.connection import get_connection
    from app.security.authentication import signup_customer

    raw_hex = uuid.uuid4().hex[:6].upper()
    username = f"PyTest{raw_hex}"
    phone = f"94{int(raw_hex, 16) % 90000000 + 10000000}"
    password = f"Shop@1{raw_hex[:4]}"
    email = f"pytest{raw_hex.lower()}@example.com"

    customer = signup_customer(
        username=username,
        mobile_number=phone,
        password=password,
        email=email,
        address="Flat 402, Madhapur, Hyderabad 500081",
    )
    cid = customer["customer_id"]
    try:
        yield customer, password, email
    finally:
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM chat_history WHERE customer_id = %s", (cid,))
                cursor.execute(
                    "DELETE FROM email_notifications WHERE customer_email = %s",
                    (email,),
                )
                cursor.execute("DELETE FROM customers WHERE customer_id = %s", (cid,))
            conn.commit()
        finally:
            conn.close()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Run Playwright E2E tests last so sync Playwright's event loop does not break pytest-asyncio."""
    non_e2e = [item for item in items if "e2e" not in item.keywords]
    e2e = [item for item in items if "e2e" in item.keywords]
    items[:] = non_e2e + e2e


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Server did not become healthy at {url}")


def _make_web_handler(api_base: str):
    web_dir = str(PROJECT_ROOT / "web")

    class _WebHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?", 1)[0] == "/config.js":
                payload = f'window.SHOPEASE_API_BASE = "{api_base}";\n'.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            super().do_GET()

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    return functools.partial(_WebHandler, directory=web_dir)


@pytest.fixture(scope="session")
def app_servers() -> Generator[str, None, None]:
    """Launch mocked-Groq FastAPI backend + static HTML/CSS/JS frontend for E2E tests."""
    api_port = _find_free_port()
    web_port = _find_free_port()
    api_base = f"http://127.0.0.1:{api_port}"
    web_base = f"http://127.0.0.1:{web_port}"

    launcher = PROJECT_ROOT / "tests" / "e2e" / "run_app_mocked.py"
    env = os.environ.copy()
    env.setdefault("GROQ_API_KEY", "gsk_test_dummy")
    env.setdefault("MYSQL_PORT", "3306")
    env["TEST_API_PORT"] = str(api_port)
    env["CORS_ORIGINS"] = web_base

    api_proc = subprocess.Popen(
        [sys.executable, str(launcher)],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    httpd = ThreadingHTTPServer(("127.0.0.1", web_port), _make_web_handler(api_base))
    web_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    web_thread.start()

    try:
        _wait_for_health(f"{api_base}/api/health")
        yield web_base
    finally:
        httpd.shutdown()
        httpd.server_close()
        api_proc.terminate()
        try:
            api_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            api_proc.kill()
            api_proc.wait(timeout=5)
