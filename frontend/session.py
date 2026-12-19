import asyncio
import threading

import streamlit as st

from app.database.repositories.chat_repo import (
    get_customer_sessions,
    get_thread_chat_history,
    save_chat_message,
)
from app.database.repositories.orders_repo import sync_order_statuses
from app.agents.support_agent import (
    build_run_config,
    create_session_thread_id,
    get_default_thread_id,
    get_pending_actions,
    initialize_agent,
)


@st.cache_resource(show_spinner=False)
def _get_shared_agent_runtime() -> dict:
    """Create one process-wide event loop, persistent MCP sessions, and compiled graph."""
    loop = asyncio.new_event_loop()
    thread = threading.Thread(
        target=loop.run_forever, daemon=True, name="agent-async-loop"
    )
    thread.start()
    future = asyncio.run_coroutine_threadsafe(initialize_agent(), loop)
    stack, graph = future.result()
    return {"loop": loop, "thread": thread, "stack": stack, "graph": graph}


def run_async(coro):
    """Run an async coroutine on the shared persistent agent event loop."""
    runtime = _get_shared_agent_runtime()
    future = asyncio.run_coroutine_threadsafe(coro, runtime["loop"])
    return future.result()


def init_session_state() -> None:
    """Initialize required Streamlit session state keys once."""
    st.session_state.setdefault("customer", None)
    st.session_state.setdefault("is_admin", False)
    st.session_state.setdefault("active_page", "store")
    st.session_state.setdefault("post_login_page", None)
    st.session_state.setdefault("pending_delivery_action", None)
    st.session_state.setdefault("pending_cart_addition", None)
    st.session_state.setdefault("active_dialog", None)
    st.session_state.setdefault("selected_product", None)
    st.session_state.setdefault("admin_section", "Overview")
    st.session_state.setdefault("post_login_dialog", None)
    st.session_state.setdefault("auth_notice", None)
    st.session_state.setdefault("carts", {"default": []})
    st.session_state.setdefault("thread_id", None)
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("pending_actions", [])
    st.session_state.setdefault("pending_toast", None)
    st.session_state.setdefault("statuses_synced", False)
    st.session_state.setdefault("agent_graph", None)
    st.session_state.setdefault("mcp_client", None)


def run_startup_sync() -> None:
    """Run 24h/48h automatic order progression once per session startup."""
    if st.session_state["statuses_synced"]:
        return
    try:
        sync_order_statuses()
    except Exception:
        pass
    st.session_state["statuses_synced"] = True


def ensure_agent_graph():
    """Return the shared persistent MCP + LangGraph runtime."""
    if st.session_state.get("agent_graph") is None:
        with st.spinner("Connecting to MCP support servers..."):
            runtime = _get_shared_agent_runtime()
            st.session_state["mcp_client"] = runtime["stack"]
            st.session_state["agent_graph"] = runtime["graph"]
    return st.session_state["agent_graph"]


def get_active_cart() -> list[dict]:
    """Return the mutable cart list for the current shopper."""
    carts = st.session_state.setdefault("carts", {"default": []})
    return carts.setdefault("default", [])


def total_cart_items() -> int:
    """Count total units currently in the active cart."""
    return sum(int(item["quantity"]) for item in get_active_cart())


def get_cart_quantity(product_id: str) -> int:
    """Return the quantity of ``product_id`` currently in the active cart."""
    for item in get_active_cart():
        if item["product_id"] == product_id:
            return int(item["quantity"])
    return 0


def validate_cart_quantity(product: dict, quantity: int) -> str | None:
    """Return an error message if ``quantity`` exceeds available stock, else None."""
    max_stock = int(product["stock_quantity"])
    requested = int(quantity)
    name = product["name"]
    if max_stock <= 0:
        return f"{name} is currently out of stock."
    if requested < 1:
        return "Quantity must be at least 1."

    existing = get_cart_quantity(product["product_id"])
    remaining = max(0, max_stock - existing)
    if existing + requested > max_stock:
        if existing > 0:
            return (
                f"Cannot add {requested} × {name}: only {max_stock} in stock "
                f"({existing} already in cart, {remaining} more allowed)."
            )
        return (
            f"Cannot add {requested} × {name}: only {max_stock} unit(s) available in stock."
        )
    return None


def add_to_cart(product: dict, quantity: int) -> None:
    """Add or increment a product in the active cart, rejecting over-stock quantities."""
    if error_msg := validate_cart_quantity(product, quantity):
        raise ValueError(error_msg)

    cart = get_active_cart()
    pid = product["product_id"]
    max_stock = int(product["stock_quantity"])
    requested = int(quantity)
    for item in cart:
        if item["product_id"] == pid:
            item["quantity"] = int(item["quantity"]) + requested
            item["max_stock"] = max_stock
            return

    cart.append(
        {
            "product_id": pid,
            "name": product["name"],
            "category": product["category"],
            "price": float(product["price"]),
            "quantity": requested,
            "max_stock": max_stock,
        }
    )


def remove_from_cart(product_id: str) -> None:
    """Remove an item from the active cart."""
    carts = st.session_state.setdefault("carts", {"default": []})
    carts["default"] = [i for i in carts.get("default", []) if i["product_id"] != product_id]


def clear_active_cart() -> None:
    """Empty the active cart after checkout."""
    st.session_state.setdefault("carts", {})["default"] = []


def welcome_message(customer: dict) -> dict[str, str]:
    """Return a clean initial greeting without persisting boilerplate to MySQL."""
    return {
        "role": "assistant",
        "content": (
            f"Hello **{customer['name']}**! How can I help with your orders, "
            "tracking, delivery rescheduling, cancellations, returns, or support tickets?"
        ),
    }


def load_thread_messages(customer: dict, thread_id: str) -> list[dict[str, str]]:
    """Load persisted messages for one thread, or return the welcome message."""
    history = get_thread_chat_history(customer["customer_id"], thread_id, limit=50)
    if history:
        return [{"role": row["role"], "content": row["content"]} for row in history]
    return [welcome_message(customer)]


def login_customer(customer: dict) -> None:
    """Initialize session state for a verified customer."""
    sessions = get_customer_sessions(customer["customer_id"], limit=15)
    thread_id = (
        sessions[0]["thread_id"]
        if sessions
        else get_default_thread_id(customer["customer_id"])
    )

    st.session_state["is_admin"] = False
    st.session_state["customer"] = customer
    st.session_state["thread_id"] = thread_id
    st.session_state["session_selector"] = thread_id
    st.session_state["pending_actions"] = []
    st.session_state["messages"] = load_thread_messages(customer, thread_id)
    st.session_state["auth_notice"] = None

    if pending_item := st.session_state.pop("pending_cart_addition", None):
        prod = pending_item["product"]
        qty = int(pending_item["quantity"])
        try:
            add_to_cart(prod, qty)
        except ValueError as exc:
            st.session_state["pending_toast"] = str(exc)
        else:
            added_msg = f"Added {qty} × {prod['name']} to your cart."
            existing_toast = st.session_state.get("pending_toast")
            st.session_state["pending_toast"] = (
                f"{existing_toast} {added_msg}" if existing_toast else added_msg
            )

    next_page = st.session_state.pop("post_login_page", None)
    if next_page:
        st.session_state["active_page"] = next_page

    next_dialog = st.session_state.pop("post_login_dialog", None)
    st.session_state["active_dialog"] = next_dialog


def start_new_chat_session(customer: dict) -> None:
    """Assign a fresh thread_id and clear the chat panel for a new conversation."""
    new_tid = create_session_thread_id(customer["customer_id"])
    st.session_state["thread_id"] = new_tid
    st.session_state["session_selector"] = new_tid
    st.session_state["pending_actions"] = []
    st.session_state["messages"] = [welcome_message(customer)]


def switch_chat_session(customer: dict, target_thread_id: str, graph) -> None:
    """Switch to an existing conversation thread and restore its messages & HITL state."""
    st.session_state["thread_id"] = target_thread_id
    st.session_state["messages"] = load_thread_messages(customer, target_thread_id)
    config = build_run_config(customer, target_thread_id)
    st.session_state["pending_actions"] = run_async(get_pending_actions(graph, config))


def logout_session() -> None:
    """Clear per-user session state and return to the storefront (keep shared MCP warm)."""
    st.session_state.clear()


def close_active_dialog() -> None:
    """Reset active dialog and post-login redirect state on modal dismissal."""
    st.session_state["active_dialog"] = None
    st.session_state["selected_product"] = None
    st.session_state["pending_cart_addition"] = None
    st.session_state["post_login_dialog"] = None
    st.session_state["auth_notice"] = None


def append_and_persist_message(
    customer_id: str, thread_id: str, role: str, content: str
) -> None:
    """Append a message to session state and persist it in MySQL."""
    st.session_state["messages"].append({"role": role, "content": content})
    save_chat_message(customer_id, thread_id, role, content)
