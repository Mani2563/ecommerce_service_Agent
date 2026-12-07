import asyncio
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.db_connection import ensure_customer_auth_columns, get_connection  
from backend.repositories.chat_repo import save_chat_message  

load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:4b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "4096"))

SENSITIVE_TOOLS = frozenset(
    {"cancel_order", "request_refund_or_replacement", "update_address"}
)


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
                SELECT customer_id, name, username, phone, email, default_address, account_type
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


def get_default_thread_id(customer_id: str) -> str:
    """Return the consistent default LangGraph thread ID for a customer."""
    return f"session_{customer_id}_main"


def create_session_thread_id(customer_id: str) -> str:
    """Create a fresh LangGraph thread ID when starting a new session."""
    return f"session_{customer_id}_{uuid.uuid4().hex[:6]}"


def build_run_config(customer: dict, thread_id: str) -> dict:
    """Build the LangGraph RunnableConfig scoped to the active customer and thread."""
    return {
        "configurable": {
            "thread_id": thread_id,
            "customer_id": customer["customer_id"],
            "customer_name": customer["name"],
        }
    }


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
    return MultiServerMCPClient(
        {
            "orders": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(BASE_DIR / "orders_mcp.py")],
            },
            "support": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(BASE_DIR / "support_mcp.py")],
            },
        }
    )


def build_graph(tools: list):
    """Build and compile the async LangGraph StateGraph with HITL approval gate."""
    llm = ChatOllama(
        model=OLLAMA_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=0,
        num_ctx=OLLAMA_NUM_CTX,
    )
    llm_with_tools = llm.bind_tools(tools)

    async def agent_node(state: MessagesState, config: RunnableConfig) -> dict:
        configurable = config.get("configurable", {})
        customer_id = configurable.get("customer_id", "UNKNOWN")
        customer_name = configurable.get("customer_name", "Customer")

        system_prompt = SystemMessage(
            content=(
                f"You are a helpful e-commerce Customer Support & Order Management Assistant.\n"
                f"Logged-in customer: {customer_name} (customer_id: '{customer_id}').\n"
                "Strict Rules:\n"
                f"1. ALWAYS pass customer_id='{customer_id}' when calling any customer, order, or ticket tool.\n"
                "2. NEVER guess or invent order statuses, dates, policies, or ticket IDs—always call tools first.\n"
                "3. NEVER invent external URLs, links, or websites (such as support.example.com). "
                "Always use the available MCP tools (such as create_support_ticket) directly.\n"
                "4. When an order is SHIPPED or OUT_FOR_DELIVERY and cannot be cancelled, instruct the customer "
                "to refuse delivery at the doorstep. NEVER suggest a replacement or refund while an order is "
                "still in transit—refunds and replacements are strictly for DELIVERED orders only.\n"
                "5. If a tool blocks an action or a human supervisor rejects it, explain the exact reason "
                "politely and suggest only valid next steps.\n"
                "6. Keep responses concise, professional, and grounded strictly in tool outputs."
            )
        )
        response = await llm_with_tools.ainvoke([system_prompt, *state["messages"]])
        return {"messages": [response]}

    def route_after_agent(state: MessagesState) -> Literal["approval_gate", "tools", "__end__"]:
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        if not tool_calls:
            return END
        if any(call["name"] in SENSITIVE_TOOLS for call in tool_calls):
            return "approval_gate"
        return "tools"

    def approval_gate(state: MessagesState) -> Command[Literal["tools", "agent_node"]]:
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        pending_actions = [
            {"name": call["name"], "args": call["args"], "id": call["id"]}
            for call in tool_calls
            if call["name"] in SENSITIVE_TOOLS
        ]

        # Pause execution before any sensitive database mutation occurs.
        decision = interrupt({"pending_actions": pending_actions})

        approved = (
            decision is True
            or (isinstance(decision, str) and decision.strip().lower() in {"y", "yes", "true"})
        )
        if approved:
            return Command(goto="tools")

        rejected_messages = [
            ToolMessage(
                tool_call_id=call["id"],
                name=call["name"],
                content="Action rejected by human supervisor. Inform the customer politely.",
            )
            for call in tool_calls
        ]
        return Command(goto="agent_node", update={"messages": rejected_messages})

    tool_node = ToolNode(tools, handle_tool_errors=True)

    workflow = StateGraph(MessagesState)
    workflow.add_node("agent_node", agent_node)
    workflow.add_node("approval_gate", approval_gate)
    workflow.add_node("tools", tool_node)

    workflow.add_edge(START, "agent_node")
    workflow.add_conditional_edges(
        "agent_node",
        route_after_agent,
        {"approval_gate": "approval_gate", "tools": "tools", END: END},
    )
    workflow.add_edge("tools", "agent_node")

    return workflow.compile(checkpointer=InMemorySaver())


def _extract_pending_actions(result: dict, state_snapshot) -> list[dict]:
    """Extract pending HITL actions from either the invoke result or graph state."""
    interrupts = result.get("__interrupt__") or []
    if interrupts:
        payload = interrupts[0].value
        if isinstance(payload, dict):
            return payload.get("pending_actions", [])

    for task in getattr(state_snapshot, "tasks", ()) or ():
        for intr in getattr(task, "interrupts", ()) or ():
            payload = intr.value
            if isinstance(payload, dict):
                return payload.get("pending_actions", [])
    return []


async def initialize_agent() -> tuple[MultiServerMCPClient, object]:
    """Connect to both MCP stdio servers and return the client and compiled graph."""
    client = build_mcp_client()
    tools = await client.get_tools()
    graph = build_graph(tools)
    return client, graph


async def get_pending_actions(graph, config: dict) -> list[dict]:
    """Return any pending HITL interrupt actions saved on a graph thread."""
    state_snapshot = await graph.aget_state(config)
    return _extract_pending_actions({}, state_snapshot)


async def _inspect_turn_result(
    graph, result: dict, config: dict
) -> tuple[str | None, list[dict]]:
    """Return (final_response, pending_actions) after invoking or resuming the graph."""
    state_snapshot = await graph.aget_state(config)
    has_interrupt = bool(result.get("__interrupt__")) or any(
        getattr(t, "interrupts", None) for t in (state_snapshot.tasks or ())
    )
    if has_interrupt:
        return None, _extract_pending_actions(result, state_snapshot)

    final_message = result["messages"][-1]
    return str(final_message.content), []


async def run_agent_turn(
    graph, user_input: str, config: dict
) -> tuple[str | None, list[dict]]:
    """Invoke the LangGraph agent for one user message and inspect for HITL interrupts."""
    result = await graph.ainvoke(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
    )
    return await _inspect_turn_result(graph, result, config)


async def resume_agent_turn(
    graph, decision: str | bool, config: dict
) -> tuple[str | None, list[dict]]:
    """Resume an interrupted LangGraph turn with a supervisor approval decision."""
    result = await graph.ainvoke(Command(resume=decision), config=config)
    return await _inspect_turn_result(graph, result, config)


async def main() -> None:
    """Connect to both MCP servers and run the interactive HITL support loop."""
    _, graph = await initialize_agent()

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


if __name__ == "__main__":
    asyncio.run(main())
