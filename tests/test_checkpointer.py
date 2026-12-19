import asyncio
import sys
import unittest
import uuid
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.checkpoint.base import empty_checkpoint

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from app.agents.support_agent import (  # noqa: E402
    build_mcp_client,
    build_run_config,
    get_pending_actions,
    resume_agent_turn,
    run_agent_turn,
)
from app.database.connection import get_connection  # noqa: E402
from app.database.repositories.catalog_repo import (  # noqa: E402
    list_products,
    place_cart_order,
)
from app.database.repositories.chat_repo import (  # noqa: E402
    get_customer_sessions,
    get_thread_chat_history,
    save_chat_message,
)
from app.graph.checkpointer import (  # noqa: E402
    MySQLCheckpointSaver,
    ensure_checkpoint_tables,
    get_checkpointer,
)
from app.graph.workflow import build_graph  # noqa: E402
from app.security.authentication import signup_customer  # noqa: E402


class _FakeLLM:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.recorded_calls: list[list] = []

    async def ainvoke(self, messages: list):
        self.recorded_calls.append(list(messages))
        return await self._handler(messages, len(self.recorded_calls))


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


class MySQLCheckpointerTests(unittest.TestCase):
    def test_saver_crud_writes_ordering_list_and_mysql_tables(self) -> None:
        async def _run() -> None:
            ensure_checkpoint_tables()
            saver = get_checkpointer()
            self.assertIsInstance(saver, MySQLCheckpointSaver)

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
                self.assertEqual(saved_cfg1["configurable"]["checkpoint_id"], cp1["id"])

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
                self.assertIsNotNone(loaded)
                self.assertEqual(loaded.checkpoint["id"], cp1["id"])
                self.assertEqual(
                    loaded.checkpoint["channel_values"]["messages"][0].content,
                    "order 101",
                )
                self.assertEqual(loaded.metadata["tag"], "alpha")
                self.assertEqual(len(loaded.pending_writes), 2)
                self.assertEqual(loaded.pending_writes[0][1], "__interrupt__")
                self.assertEqual(loaded.pending_writes[0][2], [{"action": "v2"}])
                self.assertEqual(loaded.pending_writes[1][2].content, "write_0")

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
                self.assertEqual([t.checkpoint["id"] for t in listed], [cp2["id"], cp1["id"]])

                filtered = [
                    item async for item in saver_restarted.alist(cfg1, filter={"tag": "alpha"})
                ]
                self.assertEqual([t.checkpoint["id"] for t in filtered], [cp1["id"]])

                before_cp2 = [
                    item
                    async for item in saver_restarted.alist(cfg1, before=saved_cfg2, limit=1)
                ]
                self.assertEqual([t.checkpoint["id"] for t in before_cp2], [cp1["id"]])

                other_latest = await saver_restarted.aget_tuple(cfg2_other)
                self.assertEqual(
                    other_latest.checkpoint["channel_values"]["messages"][0].content,
                    "other thread",
                )
            finally:
                await saver.adelete_thread(tid1)
                await saver.adelete_thread(tid2)

        asyncio.run(_run())

    def test_multi_turn_restart_isolation_window_and_chat_history(self) -> None:
        async def _run() -> None:
            cust_a, email_a = _create_temp_customer("A")
            cust_b, email_b = _create_temp_customer("B")
            tid_a = f"session_{cust_a['customer_id']}_testA"
            tid_b = f"session_{cust_b['customer_id']}_testB"

            async def _llm_reply(messages: list, _call_idx: int) -> AIMessage:
                last_text = messages[-1].content
                return AIMessage(content=f"Reply for: {last_text}")

            llm_1 = _FakeLLM(_llm_reply)
            llm_2 = _FakeLLM(_llm_reply)

            try:
                cfg_a = build_run_config(cust_a, tid_a)
                cfg_b = build_run_config(cust_b, tid_b)

                # Verify MySQL chat_history table still works unchanged alongside checkpoints
                save_chat_message(cust_a["customer_id"], tid_a, "user", "Where is my order 101?")

                with patch("app.graph.workflow.ChatOllama.bind_tools", return_value=llm_1):
                    graph1 = build_graph([])
                    reply1, pending1 = await run_agent_turn(
                        graph1, "Where is my order 101?", cfg_a
                    )
                    self.assertEqual(pending1, [])
                    self.assertIn("Where is my order 101?", reply1 or "")
                    save_chat_message(cust_a["customer_id"], tid_a, "assistant", reply1 or "")

                    reply_b, _ = await run_agent_turn(graph1, "Track ORD_999", cfg_b)
                    self.assertIn("Track ORD_999", reply_b or "")

                # Simulate process restart: new graph instance and new checkpointer
                with patch("app.graph.workflow.ChatOllama.bind_tools", return_value=llm_2):
                    graph2 = build_graph([])
                    restored_a = await graph2.aget_state(cfg_a)
                    restored_b = await graph2.aget_state(cfg_b)

                    a_contents = [m.content for m in restored_a.values["messages"]]
                    b_contents = [m.content for m in restored_b.values["messages"]]
                    self.assertIn("Where is my order 101?", a_contents)
                    self.assertNotIn("Track ORD_999", a_contents)
                    self.assertIn("Track ORD_999", b_contents)
                    self.assertNotIn("Where is my order 101?", b_contents)

                    # Ask a follow-up after restart and check that Turn 1 reaches LLM context
                    reply2, _ = await run_agent_turn(graph2, "Where is my order?", cfg_a)
                    self.assertIn("Where is my order?", reply2 or "")

                    prompt_msgs = llm_2.recorded_calls[0]
                    prompt_texts = [getattr(m, "content", "") for m in prompt_msgs]
                    self.assertTrue(
                        any("101" in txt for txt in prompt_texts[1:]),
                        "Restarted graph must include Turn 1 (101) from MySQL checkpoint.",
                    )
                    self.assertTrue(
                        any("[Previous reply — may be outdated]" in txt for txt in prompt_texts),
                        "Existing prepare_messages_for_llm marker must remain intact.",
                    )

                    # Push conversation past 8 messages and verify window_messages cap holds
                    for idx in range(5):
                        await run_agent_turn(graph2, f"Follow up {idx}", cfg_a)

                    latest_prompt = llm_2.recorded_calls[-1]
                    # 1 system prompt + at most 8 windowed messages
                    self.assertLessEqual(len(latest_prompt) - 1, 8)
                    full_state = await graph2.aget_state(cfg_a)
                    self.assertGreater(len(full_state.values["messages"]), 8)

                # Confirm chat_history queries remain intact
                chat_rows = get_thread_chat_history(cust_a["customer_id"], tid_a)
                self.assertEqual(len(chat_rows), 2)
                sessions = get_customer_sessions(cust_a["customer_id"])
                self.assertEqual(sessions[0]["thread_id"], tid_a)
            finally:
                _cleanup_test_records(
                    [cust_a["customer_id"], cust_b["customer_id"]],
                    [email_a, email_b],
                    [],
                    [tid_a, tid_b],
                )

        asyncio.run(_run())

    def test_hitl_interrupt_resume_and_mcp_tools_across_restart(self) -> None:
        async def _run() -> None:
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

                # Step 1 (before restart): list_customer_orders (MCP tool) -> cancel_order (HITL interrupt)
                async def _llm_before_restart(messages: list, call_idx: int) -> AIMessage:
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

                llm_before = _FakeLLM(_llm_before_restart)
                with patch("app.graph.workflow.ChatOllama.bind_tools", return_value=llm_before):
                    graph1 = build_graph(tools)
                    reply, pending = await run_agent_turn(
                        graph1, f"Please cancel my order {oid}", cfg
                    )

                self.assertIsNone(reply)
                self.assertEqual(len(pending), 1)
                self.assertEqual(pending[0]["name"], "cancel_order")
                self.assertEqual(pending[0]["args"]["order_id"], oid)

                # Verify read-only MCP tool output made it into LLM call 2
                second_call_texts = [getattr(m, "content", "") for m in llm_before.recorded_calls[1]]
                self.assertTrue(any(oid in str(txt) for txt in second_call_texts))

                # Step 2 (simulated restart): compile new graph & inspect pending interrupt from MySQL
                async def _llm_after_restart(messages: list, _call_idx: int) -> AIMessage:
                    last_content = str(messages[-1].content)
                    return AIMessage(content=f"Cancellation processed: {last_content}")

                llm_after = _FakeLLM(_llm_after_restart)
                with patch("app.graph.workflow.ChatOllama.bind_tools", return_value=llm_after):
                    graph2 = build_graph(tools)
                    restored_pending = await get_pending_actions(graph2, cfg)
                    self.assertEqual(len(restored_pending), 1)
                    self.assertEqual(restored_pending[0]["name"], "cancel_order")

                    final_reply, remaining_pending = await resume_agent_turn(graph2, "y", cfg)

                self.assertEqual(remaining_pending, [])
                self.assertIn("CANCELLED", (final_reply or "").upper())

                # Verify real MySQL order row is CANCELLED
                conn = get_connection()
                try:
                    with conn.cursor() as cursor:
                        cursor.execute(
                            "SELECT status FROM orders WHERE order_id = %s",
                            (oid,),
                        )
                        row = cursor.fetchone()
                        self.assertEqual(row["status"], "CANCELLED")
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

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
