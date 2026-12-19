import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage   
from langgraph.graph import END   

from app.agents.support_agent import (   
    MCP_SERVERS_DIR,
    SENSITIVE_TOOLS,
    build_run_config,
)
from app.graph.state import route_after_agent   
from app.graph.workflow import (   
    OLLAMA_NUM_CTX,
    OLLAMA_NUM_PREDICT,
    OLLAMA_REASONING,
    apply_no_think_directive,
    prepare_messages_for_llm,
    strip_thinking_text,
    window_messages,
)
from app.mcp_servers.support_mcp import search_store_policy   
from app.prompts.support_prompt import build_support_system_prompt   


class WorkflowRoutingTests(unittest.TestCase):
    def test_mcp_server_files_exist(self) -> None:
        self.assertTrue((MCP_SERVERS_DIR / "orders_mcp.py").is_file())
        self.assertTrue((MCP_SERVERS_DIR / "support_mcp.py").is_file())

    def test_hitl_routing(self) -> None:
        no_tools = {"messages": [SimpleNamespace(tool_calls=[])]}
        self.assertEqual(route_after_agent(no_tools), END)

        read_tool = {"messages": [SimpleNamespace(tool_calls=[{"name": "track_shipment"}])]}
        self.assertEqual(route_after_agent(read_tool), "tools")

        details_tool = {"messages": [SimpleNamespace(tool_calls=[{"name": "get_order_details"}])]}
        self.assertEqual(route_after_agent(details_tool), "tools")
        self.assertNotIn("get_order_details", SENSITIVE_TOOLS)

        for tool_name in SENSITIVE_TOOLS:
            mut_tool = {"messages": [SimpleNamespace(tool_calls=[{"name": tool_name}])]}
            self.assertEqual(route_after_agent(mut_tool), "approval_gate")

    def test_build_run_config_and_policy_search(self) -> None:
        cfg = build_run_config(
            {"customer_id": "CUST_101", "name": "Manikanta"}, "session_CUST_101_main"
        )
        self.assertEqual(cfg["configurable"]["customer_id"], "CUST_101")
        self.assertEqual(cfg["recursion_limit"], 12)
        self.assertIs(OLLAMA_REASONING, False)
        self.assertEqual(OLLAMA_NUM_CTX, 2048)
        self.assertGreaterEqual(OLLAMA_NUM_PREDICT, 1024)
        policy = search_store_policy("electronics return")
        self.assertIn("7-day", policy)
        sys_msg = build_support_system_prompt("CUST_101", "Manikanta")
        self.assertIn("get_order_details", sys_msg.content)

    def test_strip_thinking_text(self) -> None:
        self.assertEqual(
            strip_thinking_text("Okay, thinking...</think>\n\nHello Manikanta!"),
            "Hello Manikanta!",
        )
        self.assertEqual(
            strip_thinking_text("<think>hidden</think>\nHi there!"),
            "Hi there!",
        )
        self.assertEqual(strip_thinking_text("Clean reply"), "Clean reply")

    def test_apply_no_think_directive(self) -> None:
        msgs = [
            HumanMessage(content="first"),
            AIMessage(content="ok"),
            HumanMessage(content="hello"),
        ]
        out = apply_no_think_directive(msgs)
        self.assertEqual(out[0].content, "first")
        self.assertEqual(out[2].content, "hello /no_think")
        self.assertEqual(msgs[2].content, "hello")

    def test_prepare_messages_for_llm_drops_stale_tools_and_marks_old_replies(self) -> None:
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
        # Prior turn's tool call & stale OUT_FOR_DELIVERY ToolMessage are dropped
        self.assertEqual(len(prepared), 5)
        self.assertIsInstance(prepared[0], HumanMessage)
        self.assertIn("[Previous reply — may be outdated]", prepared[1].content)
        # Current turn's active tool call & live DELIVERED ToolMessage stay intact
        self.assertEqual(prepared[2].content, "where is my latest order now")
        self.assertEqual(prepared[4].content, "DELIVERED")

    def test_window_messages_preserves_human_boundary(self) -> None:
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
        self.assertIsInstance(windowed[0], HumanMessage)
        self.assertLessEqual(len(windowed), 6)
        self.assertEqual(windowed[-1].content, "turn 4")


if __name__ == "__main__":
    unittest.main()
