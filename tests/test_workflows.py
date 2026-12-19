from types import SimpleNamespace
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END

from app.agents.support_agent import (
    MCP_SERVERS_DIR,
    SENSITIVE_TOOLS,
    build_run_config,
)
from app.graph.state import route_after_agent
from app.graph.workflow import (
    GROQ_MAX_TOKENS,
    GROQ_MODEL,
    prepare_messages_for_llm,
    strip_thinking_text,
    window_messages,
)
from app.mcp_servers.support_mcp import search_store_policy
from app.prompts.support_prompt import build_support_system_prompt


@pytest.mark.unit
def test_mcp_server_files_exist() -> None:
    assert (MCP_SERVERS_DIR / "orders_mcp.py").is_file()
    assert (MCP_SERVERS_DIR / "support_mcp.py").is_file()


@pytest.mark.unit
def test_hitl_routing() -> None:
    assert route_after_agent({"messages": [SimpleNamespace(tool_calls=[])]}) == END

    read_tool = {"messages": [SimpleNamespace(tool_calls=[{"name": "track_shipment"}])]}
    assert route_after_agent(read_tool) == "tools"

    details_tool = {"messages": [SimpleNamespace(tool_calls=[{"name": "get_order_details"}])]}
    assert route_after_agent(details_tool) == "tools"
    assert "get_order_details" not in SENSITIVE_TOOLS

    for tool_name in SENSITIVE_TOOLS:
        mut_tool = {"messages": [SimpleNamespace(tool_calls=[{"name": tool_name}])]}
        assert route_after_agent(mut_tool) == "approval_gate"


@pytest.mark.unit
def test_build_run_config_groq_settings_and_policy_search() -> None:
    cfg = build_run_config(
        {"customer_id": "CUST_101", "name": "Manikanta"}, "session_CUST_101_main"
    )
    assert cfg["configurable"]["customer_id"] == "CUST_101"
    assert cfg["recursion_limit"] == 12
    assert bool(GROQ_MODEL)
    assert GROQ_MAX_TOKENS >= 1024

    policy = search_store_policy("electronics return")
    assert "7-day" in policy

    sys_msg = build_support_system_prompt("CUST_101", "Manikanta")
    assert "get_order_details" in sys_msg.content
    assert "/no_think" not in sys_msg.content


@pytest.mark.unit
def test_strip_thinking_text() -> None:
    assert strip_thinking_text("Okay, thinking...</think>\n\nHello Manikanta!") == (
        "Hello Manikanta!"
    )
    assert strip_thinking_text("<think>hidden</think>\nHi there!") == "Hi there!"
    assert strip_thinking_text("Clean reply") == "Clean reply"


@pytest.mark.unit
def test_prepare_messages_for_llm_drops_stale_tools_and_marks_old_replies() -> None:
    msgs = [
        HumanMessage(content="where is my order"),
        AIMessage(content="", tool_calls=[{"id": "1", "name": "track_shipment", "args": {}}]),
        ToolMessage(content="OUT_FOR_DELIVERY", tool_call_id="1", name="track_shipment"),
        AIMessage(content="ORD_1009 is OUT_FOR_DELIVERY"),
        HumanMessage(content="where is my latest order now"),
        AIMessage(content="", tool_calls=[{"id": "2", "name": "track_shipment", "args": {}}]),
        ToolMessage(content="DELIVERED", tool_call_id="2", name="track_shipment"),
    ]
    prepared = prepare_messages_for_llm(msgs)
    assert len(prepared) == 5
    assert isinstance(prepared[0], HumanMessage)
    assert "[Previous reply — may be outdated]" in prepared[1].content
    assert prepared[2].content == "where is my latest order now"
    assert prepared[4].content == "DELIVERED"


@pytest.mark.unit
def test_window_messages_preserves_human_boundary() -> None:
    msgs = [
        HumanMessage(content="turn 1"),
        AIMessage(content="ans 1"),
        HumanMessage(content="turn 2"),
        AIMessage(content="", tool_calls=[{"id": "1", "name": "track_shipment", "args": {}}]),
        ToolMessage(content="tracking", tool_call_id="1", name="track_shipment"),
        AIMessage(content="ans 2"),
        HumanMessage(content="turn 3"),
        AIMessage(content="ans 3"),
        HumanMessage(content="turn 4"),
    ]
    windowed = window_messages(msgs, max_messages=6)
    assert isinstance(windowed[0], HumanMessage)
    assert len(windowed) <= 6
    assert windowed[-1].content == "turn 4"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_agent_node_blocks_cross_customer_tool_call_without_db(
    fake_llm_factory,
) -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    import app.graph.workflow as wf

    async def _spoofed_call(_messages: list, _call_idx: int) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_spoof",
                    "name": "cancel_order",
                    "args": {
                        "customer_id": "CUST_999",
                        "order_id": "ORD_1001",
                        "reason": "prompt injection",
                    },
                }
            ],
        )

    fake_llm = fake_llm_factory(_spoofed_call)
    with (
        patch("app.graph.workflow.ChatGroq.bind_tools", return_value=fake_llm),
        patch("app.graph.workflow.get_checkpointer", return_value=InMemorySaver()),
    ):
        graph = wf.build_graph([])
        cfg = build_run_config({"customer_id": "CUST_101", "name": "Mani"}, "unit_scope_test")
        reply, pending = await wf.run_agent_turn(graph, "Cancel CUST_999 order", cfg)

    assert pending == []
    assert "cannot access or modify orders for another customer" in (reply or "").lower()
