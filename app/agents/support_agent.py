import asyncio
import os
import re
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

from app.database.connection import ensure_customer_auth_columns, get_connection   
from app.database.repositories.chat_repo import save_chat_message   
from app.graph.state import (   
    SENSITIVE_TOOLS,
    build_run_config,
    create_session_thread_id,
    get_default_thread_id,
)
from app.graph.workflow import (   
    GROQ_MAX_TOKENS,
    GROQ_MODEL,
    build_graph,
    get_pending_actions,
    resume_agent_turn,
    run_agent_turn,
)
from app.monitoring.logging_config import get_stderr_logger   

MCP_SERVERS_DIR = PROJECT_ROOT / "app" / "mcp_servers"
perf_logger = get_stderr_logger("shopease.perf")

__all__ = [
    "GROQ_MODEL",
    "GROQ_MAX_TOKENS",
    "SENSITIVE_TOOLS",
    "verify_customer",
    "get_default_thread_id",
    "create_session_thread_id",
    "build_run_config",
    "prompt_and_verify_customer",
    "build_mcp_client",
    "build_graph",
    "initialize_agent",
    "get_pending_actions",
    "run_agent_turn",
    "resume_agent_turn",
    "main",
]


def verify_customer(identifier: str) -> dict | None:
    """Look up a customer by Customer ID or phone number (with or without +91-)."""
    raw = identifier.strip()
    if not raw:
        return None

    digits_only = re.sub(r"\D", "", raw)
    last_10 = digits_only[-10:] if len(digits_only) >= 10 else ""

    ensure_customer_auth_columns()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT customer_id, name, username, phone, email, default_address
                FROM customers
                WHERE UPPER(customer_id) = UPPER(%s)
                   OR LOWER(COALESCE(username, '')) = LOWER(%s)
                   OR phone = %s
                   OR (%s != '' AND RIGHT(REPLACE(REPLACE(REPLACE(phone, '+', ''), '-', ''), ' ', ''), 10) = %s)
                LIMIT 1
                """,
                (raw, raw, raw, last_10, last_10),
            )
            return cursor.fetchone()
    finally:
        conn.close()


async def prompt_and_verify_customer() -> tuple[dict, str] | None:
    """Prompt until a registered customer logs in, or return None on /exit or /quit."""
    while True:
        raw = (
            await asyncio.to_thread(
                input,
                "\nEnter your registered Phone Number or Customer ID (e.g., 9876543210 or CUST_101): ",
            )
        ).strip()

        if raw.lower() in {"/exit", "/quit"}:
            return None

        customer = verify_customer(raw)
        if customer:
            thread_id = get_default_thread_id(customer["customer_id"])
            print(
                f"\nWelcome, {customer['name']}! "
                f"(Account: {customer['customer_id']} | Thread: {thread_id})"
            )
            print("Type your request, '/switch' to change account, or '/exit' to quit.")
            return customer, thread_id

        print("Customer not found. Please check your Phone Number or Customer ID and try again.")


def build_mcp_client() -> MultiServerMCPClient:
    """Configure stdio connections to both OrdersLogisticsServer and SupportPolicyServer."""
    # MCP stdio strips env vars by default; forward runtime DB/SMTP vars explicitly
    # so CI, Docker, and cloud deployments work without a local .env file.
    mcp_env = {k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}
    return MultiServerMCPClient(
        {
            "orders": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(MCP_SERVERS_DIR / "orders_mcp.py")],
                "env": mcp_env,
            },
            "support": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(MCP_SERVERS_DIR / "support_mcp.py")],
                "env": mcp_env,
            },
        }
    )


async def _time_mcp_tool(request, handler):
    """Log wall-clock execution time for each MCP tool invocation."""
    t0 = time.perf_counter()
    try:
        return await handler(request)
    finally:
        perf_logger.info(
            "mcp_tool=%s server=%s elapsed=%.3fs",
            request.name,
            request.server_name,
            time.perf_counter() - t0,
        )


async def initialize_agent() -> tuple[AsyncExitStack, object]:
    """Open persistent MCP stdio sessions and return (exit_stack, compiled_graph)."""
    t0 = time.perf_counter()
    client = build_mcp_client()
    stack = AsyncExitStack()
    try:
        tools = []
        for server_name in ("orders", "support"):
            session = await stack.enter_async_context(client.session(server_name))
            tools.extend(
                await load_mcp_tools(
                    session,
                    server_name=server_name,
                    tool_interceptors=[_time_mcp_tool],
                )
            )
        graph = build_graph(tools)
        perf_logger.info(
            "initialize_agent persistent_sessions=2 tools=%d elapsed=%.3fs",
            len(tools),
            time.perf_counter() - t0,
        )
        return stack, graph
    except Exception:
        await stack.aclose()
        raise


async def main() -> None:
    """Connect to both MCP servers and run the interactive HITL support loop."""
    stack, graph = await initialize_agent()
    try:
        session = await prompt_and_verify_customer()
        if session is None:
            print("Goodbye!")
            return
        customer, thread_id = session

        while True:
            try:
                user_input = (
                    await asyncio.to_thread(input, f"\n[{customer['customer_id']}] You: ")
                ).strip()
            except (EOFError, KeyboardInterrupt):
                print("\nExiting support session. Goodbye!")
                break

            if not user_input:
                continue

            cmd = user_input.lower()
            if cmd in {"/exit", "/quit"}:
                print("Goodbye!")
                break

            if cmd == "/switch":
                session = await prompt_and_verify_customer()
                if session is None:
                    print("Goodbye!")
                    break
                customer, thread_id = session
                continue

            config = build_run_config(customer, thread_id)
            save_chat_message(customer["customer_id"], thread_id, "user", user_input)
            final_text, pending = await run_agent_turn(graph, user_input, config)

            while pending:
                print("\n[APPROVAL REQUIRED] Sensitive action pending supervisor review:")
                for action in pending:
                    print(f"  - Tool: {action.get('name')} | Args: {action.get('args')}")

                while True:
                    approval = (await asyncio.to_thread(input, "Approve? (y/n): ")).strip().lower()
                    if approval in {"y", "yes", "n", "no"}:
                        break
                    print("Please enter 'y' or 'n'.")

                final_text, pending = await resume_agent_turn(graph, approval[0], config)

            if final_text is not None:
                save_chat_message(customer["customer_id"], thread_id, "assistant", final_text)
            print(f"\nAssistant: {final_text}")
    finally:
        await stack.aclose()


if __name__ == "__main__":
    asyncio.run(main())
