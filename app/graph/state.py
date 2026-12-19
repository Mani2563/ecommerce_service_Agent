import uuid
from typing import Literal

from langgraph.graph import END, MessagesState

SENSITIVE_TOOLS = frozenset(
    {"cancel_order", "request_refund_or_replacement", "update_address"}
)


def get_default_thread_id(customer_id: str) -> str:
    """Return the consistent default LangGraph thread ID for a customer."""
    return f"session_{customer_id}_main"


def create_session_thread_id(customer_id: str) -> str:
    """Create a fresh LangGraph thread ID when starting a new session."""
    return f"session_{customer_id}_{uuid.uuid4().hex[:6]}"


def build_run_config(customer: dict, thread_id: str) -> dict:
    """Build the LangGraph RunnableConfig scoped to the active customer and thread."""
    return {
        "recursion_limit": 12,
        "configurable": {
            "thread_id": thread_id,
            "customer_id": customer["customer_id"],
            "customer_name": customer["name"],
        },
    }


def enforce_customer_tool_scope(
    tool_calls: list[dict], authenticated_customer_id: str
) -> tuple[bool, list[str]]:
    """Reject any tool call attempting to access another customer_id."""
    clean_auth = authenticated_customer_id.strip()
    violations: list[str] = []
    for call in tool_calls:
        args = call.get("args")
        if not isinstance(args, dict):
            continue
        if "customer_id" in args and args["customer_id"] is not None:
            supplied = str(args["customer_id"]).strip()
            if supplied.upper() != clean_auth.upper():
                violations.append(supplied)
            else:
                args["customer_id"] = clean_auth
    return len(violations) == 0, violations


def route_after_agent(
    state: MessagesState,
) -> Literal["approval_gate", "tools", "__end__"]:
    """Route model output to approval_gate (HITL), tools, or END."""
    last_message = state["messages"][-1]
    tool_calls = getattr(last_message, "tool_calls", None) or []
    if not tool_calls:
        return END
    if any(call["name"] in SENSITIVE_TOOLS for call in tool_calls):
        return "approval_gate"
    return "tools"
