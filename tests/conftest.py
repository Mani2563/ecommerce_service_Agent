import os
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from collections.abc import Callable, Generator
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


def _wait_for_health(base_url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    health_url = f"{base_url}/_stcore/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Streamlit server did not become healthy at {health_url}")


@pytest.fixture(scope="session")
def streamlit_server() -> Generator[str, None, None]:
    """Launch Streamlit with mocked Groq for Playwright E2E tests."""
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    launcher = PROJECT_ROOT / "tests" / "e2e" / "run_app_mocked.py"

    env = os.environ.copy()
    env.setdefault("GROQ_API_KEY", "gsk_test_dummy")
    env.setdefault("MYSQL_PORT", "3306")

    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(launcher),
        "--server.headless",
        "true",
        "--server.address",
        "127.0.0.1",
        "--server.port",
        str(port),
        "--browser.gatherUsageStats",
        "false",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _wait_for_health(base_url)
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
