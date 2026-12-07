import asyncio
import threading

import streamlit as st

from backend.repositories.chat_repo import (
    get_customer_sessions,
    get_thread_chat_history,
    save_chat_message,
)
from backend.repositories.orders_repo import sync_order_statuses
from backend.support_agent import (
    build_run_config,
    create_session_thread_id,
    get_default_thread_id,
    get_pending_actions,
    initialize_agent,
)


def _ensure_event_loop() -> asyncio.AbstractEventLoop:
    """Create and persist one background asyncio loop across Streamlit reruns."""
    if "event_loop" not in st.session_state:
        loop = asyncio.new_event_loop()
        thread = threading.Thread(
            target=loop.run_forever, daemon=True, name="agent-async-loop"
        )
        thread.start()
        st.session_state["event_loop"] = loop
        st.session_state["event_loop_thread"] = thread
    return st.session_state["event_loop"]


def run_async(coro):
    """Run an async coroutine on the persistent session event loop."""
    loop = _ensure_event_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    return future.result()


def init_session_state() -> None:
    """Initialize required Streamlit session state keys once."""
    _ensure_event_loop()
    st.session_state.setdefault("customer", None)
    st.session_state.setdefault("is_admin", False)
    st.session_state.setdefault("active_page", "store")
    st.session_state.setdefault("post_login_page", None)
    st.session_state.setdefault("pending_delivery_action", None)
    st.session_state.setdefault("active_dialog", None)
    st.session_state.setdefault("post_login_dialog", None)
    st.session_state.setdefault("auth_notice", None)
    st.session_state.setdefault("carts", {"default": []})
    st.session_state.setdefault("family_member", "")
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
    """Compile and cache the MCP client + LangGraph checkpointer in session state."""
    if st.session_state["agent_graph"] is None:
        with st.spinner("Connecting to MCP support servers..."):
            client, graph = run_async(initialize_agent())
            st.session_state["mcp_client"] = client
            st.session_state["agent_graph"] = graph
    return st.session_state["agent_graph"]


def get_active_cart_key() -> str:
    """Return the cart bucket key (Prime supports per-family-member carts)."""
    customer = st.session_state.get("customer")
    if customer and customer.get("account_type") == "PRIME":
        member = st.session_state.get("family_member", "").strip()
        return member or customer["name"]
    return "default"


def get_active_cart() -> list[dict]:
    """Return the mutable cart list for the current shopper / Prime family member."""
    carts = st.session_state.setdefault("carts", {"default": []})
    return carts.setdefault(get_active_cart_key(), [])


def total_cart_items() -> int:
    """Count total units currently in the active cart."""
    return sum(int(item["quantity"]) for item in get_active_cart())


def add_to_cart(product: dict, quantity: int) -> None:
    """Add or increment a product in the active cart, capped by available stock."""
    cart = get_active_cart()
    pid = product["product_id"]
    max_stock = int(product["stock_quantity"])
    for item in cart:
        if item["product_id"] == pid:
            item["quantity"] = min(max_stock, int(item["quantity"]) + int(quantity))
            item["max_stock"] = max_stock
            return

    cart.append(
        {
            "product_id": pid,
            "name": product["name"],
            "category": product["category"],
            "price": float(product["price"]),
            "quantity": min(max_stock, int(quantity)),
            "max_stock": max_stock,
        }
    )


def remove_from_cart(product_id: str) -> None:
    """Remove an item from the active cart."""
    key = get_active_cart_key()
    carts = st.session_state.setdefault("carts", {"default": []})
    carts[key] = [i for i in carts.get(key, []) if i["product_id"] != product_id]


def clear_active_cart() -> None:
    """Empty the active cart after checkout."""
    key = get_active_cart_key()
    st.session_state.setdefault("carts", {})[key] = []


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
    """Initialize session state for a verified customer and preserve any guest cart."""
    sessions = get_customer_sessions(customer["customer_id"], limit=15)
    thread_id = (
        sessions[0]["thread_id"]
        if sessions
        else get_default_thread_id(customer["customer_id"])
    )
    guest_items = list(st.session_state.get("carts", {}).get("default", []))

    st.session_state["is_admin"] = False
    st.session_state["customer"] = customer
    st.session_state["thread_id"] = thread_id
    st.session_state["session_selector"] = thread_id
    st.session_state["pending_actions"] = []
    st.session_state["messages"] = load_thread_messages(customer, thread_id)
    st.session_state["auth_notice"] = None

    if customer.get("account_type") == "PRIME":
        st.session_state["family_member"] = customer["name"]
        if guest_items:
            st.session_state["carts"]["default"] = []
            for item in guest_items:
                add_to_cart(
                    {
                        "product_id": item["product_id"],
                        "name": item["name"],
                        "category": item["category"],
                        "price": item["price"],
                        "stock_quantity": item["max_stock"],
                    },
                    item["quantity"],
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
    """Stop the background loop, clear session state, and return to the storefront."""
    loop = st.session_state.get("event_loop")
    if loop is not None and loop.is_running():
        loop.call_soon_threadsafe(loop.stop)
    st.session_state.clear()


def close_active_dialog() -> None:
    """Reset active dialog and post-login redirect state on modal dismissal."""
    st.session_state["active_dialog"] = None
    st.session_state["post_login_dialog"] = None
    st.session_state["auth_notice"] = None


def append_and_persist_message(
    customer_id: str, thread_id: str, role: str, content: str
) -> None:
    """Append a message to session state and persist it in MySQL."""
    st.session_state["messages"].append({"role": role, "content": content})
    save_chat_message(customer_id, thread_id, role, content)
