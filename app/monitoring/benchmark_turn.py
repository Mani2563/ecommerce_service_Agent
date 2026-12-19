"""Diagnostic profiler breaking down one ShopEase turn across LLM, MCP, and graph overhead.

Run from d:\Agentic_AI\mcp-agent-demo using:
    .\.venv\Scripts\python.exe -m app.monitoring.benchmark_turn
    .\.venv\Scripts\python.exe -m app.monitoring.benchmark_turn --compare-baseline
"""

import argparse
import asyncio
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_ollama import ChatOllama

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.support_agent import build_mcp_client   
from app.graph.state import build_run_config   
from app.graph.workflow import (   
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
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
    load_sec = 0.0
    prefill_sec = 0.0
    gen_sec = 0.0
    prompt_tokens = 0
    eval_tokens = 0
    think_chars = 0

    for msg in ai_msgs:
        meta = getattr(msg, "response_metadata", {}) or {}
        load_sec += (meta.get("load_duration") or 0) / 1e9
        prefill_sec += (meta.get("prompt_eval_duration") or 0) / 1e9
        gen_sec += (meta.get("eval_duration") or 0) / 1e9
        prompt_tokens += int(meta.get("prompt_eval_count") or 0)
        eval_tokens += int(meta.get("eval_count") or 0)
        think_chars += len(
            (getattr(msg, "additional_kwargs", {}) or {}).get("reasoning_content") or ""
        )

    mcp_sec = sum(dur for _, dur in tool_timings)
    llm_reported_sec = load_sec + prefill_sec + gen_sec
    other_sec = max(0.0, total_sec - llm_reported_sec - mcp_sec)
    tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]

    print(f"\n=== {label} ===")
    print(f"Total wall time      : {total_sec:.3f}s")
    print(f"LLM invocations      : {len(ai_msgs)}")
    print(f"  - Model load       : {load_sec:.3f}s")
    print(f"  - Prompt prefill   : {prefill_sec:.3f}s ({prompt_tokens} prompt tokens)")
    print(f"  - Token generation : {gen_sec:.3f}s ({eval_tokens} eval tokens, think_chars={think_chars})")
    print(f"MCP tool calls       : {len(tool_timings)} calls ({mcp_sec:.3f}s) {[f'{n}:{d:.3f}s' for n, d in tool_timings]}")
    print(f"ToolMessage outputs  : {sum(len(str(m.content)) for m in tool_msgs)} chars")
    print(f"Graph + Python glue  : {other_sec:.3f}s")


async def _run_direct_baseline(query: str) -> None:
    """Measure one direct ChatOllama call without tools or LangGraph."""
    llm = ChatOllama(model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL, temperature=0, num_ctx=2048)
    t0 = time.perf_counter()
    resp = await llm.ainvoke([HumanMessage(content=query)])
    total = time.perf_counter() - t0
    _summarize_trace("Direct ChatOllama (no tools, num_ctx=2048)", total, [], [resp])


async def _run_graph_variant(
    label: str, query: str, num_ctx: int, reasoning: bool | None
) -> None:
    """Measure one complete LangGraph + MCP turn under a specified Ollama configuration."""
    import app.graph.workflow as wf

    orig_ctx, orig_reason = wf.OLLAMA_NUM_CTX, wf.OLLAMA_REASONING
    wf.OLLAMA_NUM_CTX = num_ctx
    wf.OLLAMA_REASONING = reasoning  # type: ignore[assignment]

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
        wf.OLLAMA_NUM_CTX = orig_ctx
        wf.OLLAMA_REASONING = orig_reason
        await stack.aclose()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Profile ShopEase Turn-1 latency")
    parser.add_argument("--query", default=DEFAULT_QUERY)
    parser.add_argument(
        "--compare-baseline",
        action="store_true",
        help="Also run the slow original config (num_ctx=4096, reasoning=None).",
    )
    args = parser.parse_args()

    await _run_direct_baseline(args.query)
    await _run_graph_variant(
        "Optimized LangGraph + Persistent MCP (num_ctx=2048, /no_think)",
        args.query,
        num_ctx=2048,
        reasoning=None,
    )
    if args.compare_baseline:
        await _run_graph_variant(
            "Original Baseline Config (num_ctx=4096, reasoning=None)",
            args.query,
            num_ctx=4096,
            reasoning=None,
        )


if __name__ == "__main__":
    asyncio.run(main())
