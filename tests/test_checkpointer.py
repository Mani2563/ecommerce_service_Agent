import uuid
from contextlib import AsyncExitStack
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.checkpoint.base import empty_checkpoint

from app.agents.support_agent import (
    build_mcp_client,
    build_run_config,
    get_pending_actions,
    resume_agent_turn,
    run_agent_turn,
)
from app.database.connection import get_connection
from app.database.repositories.catalog_repo import (
    list_products,
    place_cart_order,
)
from app.database.repositories.chat_repo import (
    get_customer_sessions,
    get_thread_chat_history,
    save_chat_message,
)
from app.graph.checkpointer import (
    MySQLCheckpointSaver,
    ensure_checkpoint_tables,
    get_checkpointer,
)
from app.graph.workflow import build_graph
from app.security.authentication import signup_customer


def _create_temp_customer(tag_suffix: str) -> tuple[dict, str]:
    raw_hex = uuid.uuid4().hex[:5].upper()
    tag = f"{raw_hex}{tag_suffix}"
    username = f"CpTest{tag}"
    phone = f"94{int(raw_hex, 16) % 90000000 + 10000000}"
    password = f"Shop@1{raw_hex[:4]}"
    email = f"cptest{tag.lower()}@example.com"
    customer = signup_customer(
        username=username,
        mobile_number=phone,
        password=password,
        email=email,
        address="Flat 402, Madhapur, Hyderabad 500081",
    )
    return customer, email


def _cleanup_test_records(
    customer_ids: list[str],
    emails: list[str],
    order_ids: list[str],
    thread_ids: list[str],
    restore_stock: tuple[str, int] | None = None,
) -> None:
    saver = get_checkpointer()
    for tid in thread_ids:
        saver.delete_thread(tid)

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if order_ids:
                ph = ", ".join(["%s"] * len(order_ids))
                cursor.execute(
                    f"DELETE FROM shipment_events WHERE order_id IN ({ph})",
                    tuple(order_ids),
                )
                cursor.execute(
                    f"DELETE FROM orders WHERE order_id IN ({ph})",
                    tuple(order_ids),
                )
            if customer_ids:
                ph = ", ".join(["%s"] * len(customer_ids))
                cursor.execute(
                    f"DELETE FROM chat_history WHERE customer_id IN ({ph})",
                    tuple(customer_ids),
                )
                cursor.execute(
                    f"DELETE FROM customers WHERE customer_id IN ({ph})",
                    tuple(customer_ids),
                )
            if emails:
                ph = ", ".join(["%s"] * len(emails))
                cursor.execute(
                    f"DELETE FROM email_notifications WHERE customer_email IN ({ph})",
                    tuple(emails),
                )
            if restore_stock is not None:
                pid, orig_qty = restore_stock
                cursor.execute(
                    "UPDATE products SET stock_quantity = %s WHERE product_id = %s",
                    (orig_qty, pid),
                )
        conn.commit()
    finally:
        conn.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_saver_crud_writes_ordering_list_and_mysql_tables() -> None:
    ensure_checkpoint_tables()
    saver = get_checkpointer()
    assert isinstance(saver, MySQLCheckpointSaver)

    tid1 = f"test_cp_{uuid.uuid4().hex[:8]}"
    tid2 = f"test_cp_{uuid.uuid4().hex[:8]}"
    try:
        cfg1 = {"configurable": {"thread_id": tid1, "checkpoint_ns": ""}}
        cp1 = empty_checkpoint()
        cp1["id"] = "00000001-0000-0000-0000-000000000001"
        cp1["channel_values"] = {"messages": [HumanMessage(content="order 101")]}
        cp1["channel_versions"] = {"messages": saver.get_next_version(None, None)}

        saved_cfg1 = await saver.aput(
            cfg1,
            cp1,
            {"source": "loop", "step": 1, "tag": "alpha"},
            cp1["channel_versions"],
        )
        assert saved_cfg1["configurable"]["checkpoint_id"] == cp1["id"]

        await saver.aput_writes(
            saved_cfg1,
            [("messages", HumanMessage(content="write_0"))],
            task_id="task-1",
            task_path="node_a",
        )
        # Duplicate positive idx write must keep original value
        await saver.aput_writes(
            saved_cfg1,
            [("messages", HumanMessage(content="write_duplicate"))],
            task_id="task-1",
            task_path="node_a",
        )
        # Negative idx special write (__interrupt__) updates on conflict
        await saver.aput_writes(
            saved_cfg1,
            [("__interrupt__", [{"action": "v1"}])],
            task_id="task-1",
            task_path="node_a",
        )
        await saver.aput_writes(
            saved_cfg1,
            [("__interrupt__", [{"action": "v2"}])],
            task_id="task-1",
            task_path="node_a",
        )

        # Fresh instance (simulating process restart)
        saver_restarted = get_checkpointer()
        loaded = await saver_restarted.aget_tuple(cfg1)
        assert loaded is not None
        assert loaded.checkpoint["id"] == cp1["id"]
        assert loaded.checkpoint["channel_values"]["messages"][0].content == "order 101"
        assert loaded.metadata["tag"] == "alpha"
        assert len(loaded.pending_writes) == 2
        assert loaded.pending_writes[0][1] == "__interrupt__"
        assert loaded.pending_writes[0][2] == [{"action": "v2"}]
        assert loaded.pending_writes[1][2].content == "write_0"

        # Second checkpoint on same thread + isolated second thread
        cp2 = empty_checkpoint()
        cp2["id"] = "00000002-0000-0000-0000-000000000002"
        cp2["channel_values"] = {"messages": [HumanMessage(content="follow up")]}
        cp2["channel_versions"] = {
            "messages": saver.get_next_version(cp1["channel_versions"]["messages"], None)
        }
        saved_cfg2 = await saver.aput(
            saved_cfg1,
            cp2,
            {"source": "loop", "step": 2, "tag": "beta"},
            cp2["channel_versions"],
        )

        cfg2_other = {"configurable": {"thread_id": tid2, "checkpoint_ns": ""}}
        cp_other = empty_checkpoint()
        cp_other["id"] = "00000001-0000-0000-0000-000000000009"
        cp_other["channel_values"] = {"messages": [HumanMessage(content="other thread")]}
        cp_other["channel_versions"] = {"messages": saver.get_next_version(None, None)}
        await saver.aput(
            cfg2_other,
            cp_other,
            {"source": "loop", "step": 1, "tag": "gamma"},
            cp_other["channel_versions"],
        )

        listed = [item async for item in saver_restarted.alist(cfg1)]
        assert [t.checkpoint["id"] for t in listed] == [cp2["id"], cp1["id"]]

        filtered = [
            item async for item in saver_restarted.alist(cfg1, filter={"tag": "alpha"})
        ]
        assert [t.checkpoint["id"] for t in filtered] == [cp1["id"]]

        before_cp2 = [
            item async for item in saver_restarted.alist(cfg1, before=saved_cfg2, limit=1)
        ]
        assert [t.checkpoint["id"] for t in before_cp2] == [cp1["id"]]

        other_latest = await saver_restarted.aget_tuple(cfg2_other)
        assert other_latest.checkpoint["channel_values"]["messages"][0].content == (
            "other thread"
        )
    finally:
        await saver.adelete_thread(tid1)
        await saver.adelete_thread(tid2)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_multi_turn_restart_isolation_window_and_chat_history(
    fake_llm_factory,
) -> None:
    cust_a, email_a = _create_temp_customer("A")
    cust_b, email_b = _create_temp_customer("B")
    tid_a = f"session_{cust_a['customer_id']}_testA"
    tid_b = f"session_{cust_b['customer_id']}_testB"

    async def _llm_reply(messages: list, _call_idx: int) -> AIMessage:
        return AIMessage(content=f"Reply for: {messages[-1].content}")

    llm_1 = fake_llm_factory(_llm_reply)
    llm_2 = fake_llm_factory(_llm_reply)

    try:
        cfg_a = build_run_config(cust_a, tid_a)
        cfg_b = build_run_config(cust_b, tid_b)

        save_chat_message(cust_a["customer_id"], tid_a, "user", "Where is my order 101?")

        with patch("app.graph.workflow.ChatGroq.bind_tools", return_value=llm_1):
            graph1 = build_graph([])
            reply1, pending1 = await run_agent_turn(
                graph1, "Where is my order 101?", cfg_a
            )
            assert pending1 == []
            assert "Where is my order 101?" in (reply1 or "")
            save_chat_message(cust_a["customer_id"], tid_a, "assistant", reply1 or "")

            reply_b, _ = await run_agent_turn(graph1, "Track ORD_999", cfg_b)
            assert "Track ORD_999" in (reply_b or "")

        # Simulate process restart: new graph instance and new checkpointer
        with patch("app.graph.workflow.ChatGroq.bind_tools", return_value=llm_2):
            graph2 = build_graph([])
            restored_a = await graph2.aget_state(cfg_a)
            restored_b = await graph2.aget_state(cfg_b)

            a_contents = [m.content for m in restored_a.values["messages"]]
            b_contents = [m.content for m in restored_b.values["messages"]]
            assert "Where is my order 101?" in a_contents
            assert "Track ORD_999" not in a_contents
            assert "Track ORD_999" in b_contents
            assert "Where is my order 101?" not in b_contents

            reply2, _ = await run_agent_turn(graph2, "Where is my order?", cfg_a)
            assert "Where is my order?" in (reply2 or "")

            prompt_msgs = llm_2.recorded_calls[0]
            prompt_texts = [getattr(m, "content", "") for m in prompt_msgs]
            assert any("101" in txt for txt in prompt_texts[1:])
            assert any(
                "[Previous reply — may be outdated]" in txt for txt in prompt_texts
            )

            for idx in range(5):
                await run_agent_turn(graph2, f"Follow up {idx}", cfg_a)

            latest_prompt = llm_2.recorded_calls[-1]
            assert len(latest_prompt) - 1 <= 8
            full_state = await graph2.aget_state(cfg_a)
            assert len(full_state.values["messages"]) > 8

        chat_rows = get_thread_chat_history(cust_a["customer_id"], tid_a)
        assert len(chat_rows) == 2
        sessions = get_customer_sessions(cust_a["customer_id"])
        assert sessions[0]["thread_id"] == tid_a
    finally:
        _cleanup_test_records(
            [cust_a["customer_id"], cust_b["customer_id"]],
            [email_a, email_b],
            [],
            [tid_a, tid_b],
        )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_hitl_interrupt_resume_and_mcp_tools_across_restart(
    fake_llm_factory,
) -> None:
    cust, email = _create_temp_customer("H")
    cid = cust["customer_id"]
    prod = next(p for p in list_products() if p["product_id"] == "PROD_05")
    orig_stock = int(prod["stock_quantity"])
    placed = place_cart_order(
        cid,
        [
            {
                "product_id": prod["product_id"],
                "name": prod["name"],
                "category": prod["category"],
                "price": float(prod["price"]),
                "quantity": 1,
                "stock_quantity": orig_stock,
            }
        ],
        "Flat 402, Madhapur, Hyderabad 500081",
        payment_amount=float(prod["price"]),
    )
    oid = placed["order_ids"][0]
    tid = f"session_{cid}_hitl"
    cfg = build_run_config(cust, tid)

    client = build_mcp_client()
    stack = AsyncExitStack()
    try:
        tools = []
        for server_name in ("orders", "support"):
            session = await stack.enter_async_context(client.session(server_name))
            tools.extend(await load_mcp_tools(session, server_name=server_name))

        async def _llm_before_restart(_messages: list, call_idx: int) -> AIMessage:
            if call_idx == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_list_1",
                            "name": "list_customer_orders",
                            "args": {"customer_id": cid},
                        }
                    ],
                )
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_cancel_1",
                        "name": "cancel_order",
                        "args": {
                            "order_id": oid,
                            "customer_id": cid,
                            "reason": "Changed mind",
                        },
                    }
                ],
            )

        llm_before = fake_llm_factory(_llm_before_restart)
        with patch("app.graph.workflow.ChatGroq.bind_tools", return_value=llm_before):
            graph1 = build_graph(tools)
            reply, pending = await run_agent_turn(
                graph1, f"Please cancel my order {oid}", cfg
            )

        assert reply is None
        assert len(pending) == 1
        assert pending[0]["name"] == "cancel_order"
        assert pending[0]["args"]["order_id"] == oid

        second_call_texts = [
            getattr(m, "content", "") for m in llm_before.recorded_calls[1]
        ]
        assert any(oid in str(txt) for txt in second_call_texts)

        async def _llm_after_restart(messages: list, _call_idx: int) -> AIMessage:
            return AIMessage(content=f"Cancellation processed: {messages[-1].content}")

        llm_after = fake_llm_factory(_llm_after_restart)
        with patch("app.graph.workflow.ChatGroq.bind_tools", return_value=llm_after):
            graph2 = build_graph(tools)
            restored_pending = await get_pending_actions(graph2, cfg)
            assert len(restored_pending) == 1
            assert restored_pending[0]["name"] == "cancel_order"

            final_reply, remaining_pending = await resume_agent_turn(graph2, "y", cfg)

        assert remaining_pending == []
        assert "CANCELLED" in (final_reply or "").upper()

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT status FROM orders WHERE order_id = %s", (oid,))
                row = cursor.fetchone()
                assert row["status"] == "CANCELLED"
        finally:
            conn.close()
    finally:
        await stack.aclose()
        _cleanup_test_records(
            [cid],
            [email],
            [oid],
            [tid],
            restore_stock=("PROD_05", orig_stock),
        )
