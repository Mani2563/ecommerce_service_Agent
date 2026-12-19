import json
import time

import streamlit as st

from app.database.repositories.chat_repo import get_customer_sessions
from app.agents.support_agent import build_run_config, resume_agent_turn, run_agent_turn
from app.monitoring.logging_config import get_stderr_logger
from frontend.session import (
    append_and_persist_message,
    close_active_dialog,
    ensure_agent_graph,
    run_async,
    start_new_chat_session,
    switch_chat_session,
)

QUICK_SUGGESTIONS = {
    ":material/local_shipping: Track my latest order": "Show my recent orders and track the latest shipment.",
    ":material/policy: Check return policy": "What is ShopEase's return and replacement policy?",
    ":material/calendar_month: Reschedule delivery": "Can I reschedule my active delivery?",
}

perf_logger = get_stderr_logger("shopease.perf")


def _format_session_label(session: dict) -> str:
    """Format a compact human-readable label for a saved conversation thread."""
    raw_title = " ".join(str(session.get("title", "Conversation")).split())
    preview = raw_title if len(raw_title) <= 38 else f"{raw_title[:35]}..."
    last_active = session.get("last_active")
    ts = (
        last_active.strftime("%d %b, %I:%M %p")
        if hasattr(last_active, "strftime")
        else str(last_active or "")
    )
    count = session.get("message_count", 0)
    return f"{preview} · {ts} ({count} msgs)"


def _render_hitl_approval_card(graph, config: dict) -> None:
    """Render the HITL approval warning and Approve/Reject buttons when interrupted."""
    pending = st.session_state["pending_actions"]
    if not pending:
        return

    details_lines = []
    for action in pending:
        args_pretty = json.dumps(action.get("args", {}), indent=2)
        details_lines.append(
            f"- **Tool:** `{action.get('name')}`\n```json\n{args_pretty}\n```"
        )

    st.warning("\n".join(details_lines), title="Supervisor approval required")

    col_approve, col_reject = st.columns(2)
    approve_clicked = col_approve.button(
        "Approve", type="primary", width="stretch", key="hitl_approve"
    )
    reject_clicked = col_reject.button(
        "Reject", width="stretch", key="hitl_reject"
    )

    if approve_clicked or reject_clicked:
        decision = "y" if approve_clicked else "n"
        try:
            with st.status(
                ":shimmer[Executing approved action...]",
                type="compact",
                state="running",
            ) as action_status:
                final_text, next_pending = run_async(
                    resume_agent_turn(graph, decision, config)
                )
                action_status.update(label="Action completed", state="complete")
        except Exception as exc:
            st.error(f"Error resuming agent: {exc}")
            return

        st.session_state["pending_actions"] = next_pending
        if final_text is not None:
            append_and_persist_message(
                config["configurable"]["customer_id"],
                config["configurable"]["thread_id"],
                "assistant",
                final_text,
            )
        st.rerun()


def _on_new_chat_click(customer: dict) -> None:
    """Start a fresh chat thread before widgets instantiate on rerun."""
    if any(m["role"] == "user" for m in st.session_state.get("messages", [])):
        start_new_chat_session(customer)


def _send_user_turn(customer: dict, graph, config: dict, clean_prompt: str, chat_box) -> None:
    """Persist user message, show live thinking/searching status, and persist reply."""
    t_req0 = time.perf_counter()
    append_and_persist_message(
        customer["customer_id"],
        st.session_state["thread_id"],
        "user",
        clean_prompt,
    )
    with chat_box:
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(clean_prompt)

        with st.chat_message("assistant", avatar=":material/smart_toy:"):
            with st.status(
                ":shimmer[Thinking & searching your order records...]",
                type="compact",
                state="running",
            ) as thinking_status:
                try:
                    with st.status(
                        "Checking store policies, tracking & order details...",
                        type="step",
                        state="running",
                    ):
                        final_text, pending = run_async(
                            run_agent_turn(graph, clean_prompt, config)
                        )
                except Exception as exc:
                    thinking_status.update(label="Search failed", state="error")
                    st.error(f"Agent execution failed: {exc}")
                    return
                thinking_status.update(
                    label="Approval required" if pending else "Response ready",
                    state="complete",
                )
            if final_text and final_text.strip():
                st.markdown(final_text)

    perf_logger.info("ui_user_turn total=%.3fs", time.perf_counter() - t_req0)
    st.session_state["pending_actions"] = pending
    if final_text is not None:
        clean_reply = final_text.strip()
        if clean_reply:
            append_and_persist_message(
                customer["customer_id"],
                st.session_state["thread_id"],
                "assistant",
                final_text,
            )
        else:
            st.warning("The assistant returned an empty response. Please try again.")
            return
    st.rerun(scope="fragment")


@st.dialog("Support assistant", width="large", on_dismiss=close_active_dialog)
def render_support_chat_dialog(customer: dict) -> None:
    """Render Panel 3: Support chat modal with online status, quick chips, history, and HITL."""
    hdr_l, hdr_r = st.columns([3.5, 1.5], vertical_alignment="center")
    with hdr_l:
        st.markdown("**ShopEase AI support**")
        st.caption(f"Connected as **{customer['name']}** (`{customer['customer_id']}`)")
    with hdr_r:
        with st.container(horizontal_alignment="right"):
            st.badge("Online", icon=":material/check_circle:", color="green")

    try:
        graph = ensure_agent_graph()
    except Exception as exc:
        st.error(f"Failed to initialize support agent: {exc}")
        return

    sessions = get_customer_sessions(customer["customer_id"], limit=15)
    current_tid = st.session_state["thread_id"]
    saved_ids = [s["thread_id"] for s in sessions]

    session_options: list[str] = []
    session_labels: dict[str, str] = {}
    if current_tid not in saved_ids:
        session_options.append(current_tid)
        session_labels[current_tid] = "New conversation (current)"

    for s in sessions:
        tid = s["thread_id"]
        session_options.append(tid)
        session_labels[tid] = _format_session_label(s)

    if st.session_state.get("session_selector") not in session_options:
        st.session_state["session_selector"] = current_tid

    sel_col, new_col = st.columns([3.5, 1.2], vertical_alignment="bottom")
    with sel_col:
        selected_tid = st.selectbox(
            "Conversations",
            options=session_options,
            format_func=lambda tid: session_labels.get(tid, tid),
            key="session_selector",
        )
    with new_col:
        st.button(
            "New chat",
            icon=":material/add_comment:",
            width="stretch",
            key="new_chat_session",
            on_click=_on_new_chat_click,
            args=(customer,),
        )

    if selected_tid != current_tid:
        switch_chat_session(customer, selected_tid, graph)
        st.rerun(scope="fragment")

    chat_box = st.container(height=390)
    with chat_box:
        for msg in st.session_state["messages"]:
            avatar = (
                ":material/smart_toy:"
                if msg["role"] == "assistant"
                else ":material/person:"
            )
            with st.chat_message(msg["role"], avatar=avatar):
                st.markdown(msg["content"])

    config = build_run_config(customer, st.session_state["thread_id"])
    _render_hitl_approval_card(graph, config)

    has_pending = bool(st.session_state["pending_actions"])
    has_user_turns = any(m["role"] == "user" for m in st.session_state["messages"])

    if not has_user_turns and not has_pending:
        picked_chip = st.pills(
            "Suggested prompts",
            options=list(QUICK_SUGGESTIONS.keys()),
            label_visibility="collapsed",
            key=f"chat_suggestions_{current_tid}",
        )
        if picked_chip:
            _send_user_turn(customer, graph, config, QUICK_SUGGESTIONS[picked_chip], chat_box)
            return

    with st.form("dialog_chat_form", clear_on_submit=True):
        input_col, send_col = st.columns([5, 1], vertical_alignment="bottom")
        with input_col:
            prompt = st.text_input(
                "Message",
                label_visibility="collapsed",
                placeholder="Ask about orders, tracking, rescheduling, cancellations, or returns...",
                disabled=has_pending,
                key="dialog_chat_input",
            )
        with send_col:
            submitted = st.form_submit_button(
                "Send",
                icon=":material/send:",
                type="primary",
                width="stretch",
                disabled=has_pending,
            )

    if submitted and prompt.strip():
        _send_user_turn(customer, graph, config, prompt.strip(), chat_box)
