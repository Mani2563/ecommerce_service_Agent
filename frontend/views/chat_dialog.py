import json

import streamlit as st

from backend.repositories.chat_repo import get_customer_sessions
from backend.support_agent import build_run_config, resume_agent_turn, run_agent_turn
from frontend.session import (
    append_and_persist_message,
    close_active_dialog,
    ensure_agent_graph,
    run_async,
    start_new_chat_session,
    switch_chat_session,
)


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
            with st.spinner("Completing action..."):
                final_text, next_pending = run_async(
                    resume_agent_turn(graph, decision, config)
                )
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


@st.dialog("💬 Support Assistant", width="large", on_dismiss=close_active_dialog)
def render_support_chat_dialog(customer: dict) -> None:
    """Render the floating Support Assistant modal with history, HITL, and input form."""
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
        if st.button(
            "New Chat",
            icon=":material/add_comment:",
            width="stretch",
            key="new_chat_session",
        ):
            if any(m["role"] == "user" for m in st.session_state["messages"]):
                start_new_chat_session(customer)
                st.rerun(scope="fragment")

    if selected_tid != current_tid:
        switch_chat_session(customer, selected_tid, graph)
        st.rerun(scope="fragment")

    chat_box = st.container(height=420)
    with chat_box:
        for msg in st.session_state["messages"]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    config = build_run_config(customer, st.session_state["thread_id"])
    _render_hitl_approval_card(graph, config)

    has_pending = bool(st.session_state["pending_actions"])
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
                "Send", type="primary", width="stretch", disabled=has_pending
            )

    if submitted and prompt.strip():
        clean_prompt = prompt.strip()
        append_and_persist_message(
            customer["customer_id"],
            st.session_state["thread_id"],
            "user",
            clean_prompt,
        )
        with chat_box:
            with st.chat_message("user"):
                st.markdown(clean_prompt)

        try:
            with st.spinner("Processing your request..."):
                final_text, pending = run_async(
                    run_agent_turn(graph, clean_prompt, config)
                )
        except Exception as exc:
            st.error(f"Agent execution failed: {exc}")
            return

        st.session_state["pending_actions"] = pending
        if final_text is not None:
            append_and_persist_message(
                customer["customer_id"],
                st.session_state["thread_id"],
                "assistant",
                final_text,
            )
        st.rerun()
