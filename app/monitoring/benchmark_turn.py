"""Diagnostic profiler breaking down one ShopEase turn across Groq LLM, MCP, and graph overhead.

Run from the project root using:
    .\.venv\Scripts\python.exe -m app.monitoring.benchmark_turn
"""

import argparse
import asyncio
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_groq import ChatGroq
from langchain_mcp_adapters.tools import load_mcp_tools

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.support_agent import build_mcp_client   
from app.graph.state import build_run_config   
from app.graph.workflow import (   
    GROQ_MAX_TOKENS,
    GROQ_MODEL,
    build_graph,
    run_agent_turn,
)

DEFAULT_QUERY = "what are the items i ordered and still not deleveried"
DEMO_CUSTOMER = {"customer_id": "CUST_101", "name": "Manikanta"}


def _summarize_trace(
    label: str,
    total_sec: float,
    tool_timings: list[tuple[str, float]],
    messages: list,
) -> None:
    """Print an exact stage-by-stage latency attribution table for one turn."""
    ai_msgs = [m for m in messages if isinstance(m, AIMessage)]
    prompt_tokens = 0
    completion_tokens = 0
    think_chars = 0

    for msg in ai_msgs:
        usage = getattr(msg, "usage_metadata", None) or {}
        meta = getattr(msg, "response_metadata", {}) or {}
        token_usage = meta.get("token_usage") or {}
        prompt_tokens += int(
            usage.get("input_tokens") or token_usage.get("prompt_tokens") or 0
        )
        completion_tokens += int(
            usage.get("output_tokens") or token_usage.get("completion_tokens") or 0
        )
        think_chars += len(
            (getattr(msg, "additional_kwargs", {}) or {}).get("reasoning_content") or ""
        )

    mcp_sec = sum(dur for _, dur in tool_timings)
    other_sec = max(0.0, total_sec - mcp_sec)
    tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]

    print(f"\n=== {label} ===")
    print(f"Total wall time      : {total_sec:.3f}s")
    print(f"LLM invocations      : {len(ai_msgs)}")
    print(f"  - Input tokens     : {prompt_tokens}")
    print(f"  - Output tokens    : {completion_tokens} (think_chars={think_chars})")
    print(f"MCP tool calls       : {len(tool_timings)} calls ({mcp_sec:.3f}s) {[f'{n}:{d:.3f}s' for n, d in tool_timings]}")
    print(f"ToolMessage outputs  : {sum(len(str(m.content)) for m in tool_msgs)} chars")
    print(f"LLM + Graph glue     : {other_sec:.3f}s")


async def _run_direct_baseline(query: str) -> None:
    """Measure one direct ChatGroq call without tools or LangGraph."""
    llm = ChatGroq(model=GROQ_MODEL, temperature=0, max_tokens=GROQ_MAX_TOKENS)
    t0 = time.perf_counter()
    resp = await llm.ainvoke([HumanMessage(content=query)])
    total = time.perf_counter() - t0
    _summarize_trace(f"Direct ChatGroq ({GROQ_MODEL}, no tools)", total, [], [resp])


async def _run_graph_variant(label: str, query: str) -> None:
    """Measure one complete LangGraph + MCP turn using ChatGroq."""
    tool_timings: list[tuple[str, float]] = []

    async def record_tool(request, handler):
        t0 = time.perf_counter()
        try:
            return await handler(request)
        finally:
            tool_timings.append((request.name, time.perf_counter() - t0))

    stack = AsyncExitStack()
    try:
        client = build_mcp_client()
        tools = []
        for server_name in ("orders", "support"):
            session = await stack.enter_async_context(client.session(server_name))
            tools.extend(
                await load_mcp_tools(
                    session, server_name=server_name, tool_interceptors=[record_tool]
                )
            )
        graph = build_graph(tools)
        cfg = build_run_config(DEMO_CUSTOMER, f"bench_{int(time.time())}")
        t0 = time.perf_counter()
        await run_agent_turn(graph, query, cfg)
        total = time.perf_counter() - t0
        snapshot = await graph.aget_state(cfg)
        _summarize_trace(label, total, tool_timings, snapshot.values.get("messages", []))
    finally:
        await stack.aclose()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Profile ShopEase Turn-1 latency")
    parser.add_argument("--query", default=DEFAULT_QUERY)
    args = parser.parse_args()

    await _run_direct_baseline(args.query)
    await _run_graph_variant(
        f"LangGraph + Persistent MCP (Groq {GROQ_MODEL})",
        args.query,
    )


if __name__ == "__main__":
    asyncio.run(main())
