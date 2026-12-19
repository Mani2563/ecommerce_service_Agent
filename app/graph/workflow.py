import os
import re
import time
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt

from app.graph.checkpointer import get_checkpointer
from app.graph.state import (
    SENSITIVE_TOOLS,
    enforce_customer_tool_scope,
    route_after_agent,
)
from app.monitoring.logging_config import get_stderr_logger
from app.prompts.support_prompt import build_support_system_prompt

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:4b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "2048"))
OLLAMA_NUM_PREDICT = int(os.getenv("OLLAMA_NUM_PREDICT", "1024"))
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "15m")
_raw_reasoning = os.getenv("OLLAMA_REASONING", "").strip().lower()
OLLAMA_REASONING: bool | None = (
    True if _raw_reasoning == "true" else (False if _raw_reasoning == "false" else None)
)

perf_logger = get_stderr_logger("shopease.perf")
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


def strip_thinking_text(text: str) -> str:
    """Remove leaked <think>...</think> or unmatched ... </think> reasoning blocks."""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    if "</think>" in cleaned.lower():
        idx = cleaned.lower().rfind("</think>")
        cleaned = cleaned[idx + len("</think>") :]
    return cleaned.lstrip()


def window_messages(messages: list, max_messages: int = 8) -> list:
    """Keep only the recent conversation window, aligned to a HumanMessage start."""
    if len(messages) <= max_messages:
        return messages
    sliced = messages[-max_messages:]
    for idx, msg in enumerate(sliced):
        if isinstance(msg, HumanMessage):
            return sliced[idx:]
    return sliced


def prepare_messages_for_llm(messages: list) -> list:
    """Drop stale prior-turn tool records and mark old assistant replies as historical."""
    last_human_idx = -1
    for idx in range(len(messages) - 1, -1, -1):
        if isinstance(messages[idx], HumanMessage):
            last_human_idx = idx
            break

    prepared: list = []
    for idx, msg in enumerate(messages):
        if idx < last_human_idx:
            if isinstance(msg, ToolMessage):
                continue
            if isinstance(msg, AIMessage):
                if getattr(msg, "tool_calls", None):
                    continue
                if isinstance(msg.content, str) and msg.content.strip():
                    prepared.append(
                        AIMessage(
                            content=f"[Previous reply — may be outdated] {msg.content}",
                            id=msg.id,
                            name=msg.name,
                        )
                    )
                continue
        prepared.append(msg)
    return prepared


def apply_no_think_directive(messages: list) -> list:
    """Append /no_think to a copy of the latest HumanMessage when reasoning is disabled."""
    if OLLAMA_REASONING is True:
        return messages
    updated = list(messages)
    for idx in range(len(updated) - 1, -1, -1):
        msg = updated[idx]
        if isinstance(msg, HumanMessage) and isinstance(msg.content, str):
            if "/no_think" not in msg.content:
                updated[idx] = HumanMessage(
                    content=f"{msg.content} /no_think",
                    id=msg.id,
                    name=msg.name,
                )
            break
    return updated


def build_graph(tools: list):
    """Build and compile the async LangGraph StateGraph with HITL approval gate."""
    llm = ChatOllama(
        model=OLLAMA_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=0,
        num_ctx=OLLAMA_NUM_CTX,
        num_predict=OLLAMA_NUM_PREDICT,
        keep_alive=OLLAMA_KEEP_ALIVE,
        reasoning=OLLAMA_REASONING,
    )
    llm_with_tools = llm.bind_tools(tools)

    async def agent_node(state: MessagesState, config: RunnableConfig) -> dict:
        configurable = config.get("configurable", {})
        customer_id = configurable.get("customer_id", "UNKNOWN")
        customer_name = configurable.get("customer_name", "Customer")

        t_p0 = time.perf_counter()
        system_prompt = build_support_system_prompt(customer_id, customer_name)
        recent_messages = apply_no_think_directive(
            prepare_messages_for_llm(window_messages(state["messages"]))
        )
        t_p1 = time.perf_counter()

        t_llm0 = time.perf_counter()
        response = await llm_with_tools.ainvoke([system_prompt, *recent_messages])
        t_llm1 = time.perf_counter()

        raw_content = getattr(response, "content", None)
        raw_chars = len(raw_content) if isinstance(raw_content, str) else 0
        if isinstance(raw_content, str):
            response.content = strip_thinking_text(raw_content)
        clean_chars = len(response.content) if isinstance(getattr(response, "content", None), str) else 0

        meta = getattr(response, "response_metadata", {}) or {}
        load_ms = (meta.get("load_duration") or 0) / 1e6
        prompt_eval_ms = (meta.get("prompt_eval_duration") or 0) / 1e6
        eval_ms = (meta.get("eval_duration") or 0) / 1e6
        think_chars = len(
            (getattr(response, "additional_kwargs", {}) or {}).get("reasoning_content")
            or ""
        )
        tool_calls = getattr(response, "tool_calls", None) or []
        perf_logger.info(
            "agent_node prompt_build=%.4fs llm_total=%.3fs load=%.0fms prefill=%.0fms "
            "gen=%.0fms prompt_tok=%s eval_tok=%s think_chars=%d raw_chars=%d clean_chars=%d msgs=%d tool_calls=%d",
            t_p1 - t_p0,
            t_llm1 - t_llm0,
            load_ms,
            prompt_eval_ms,
            eval_ms,
            meta.get("prompt_eval_count"),
            meta.get("eval_count"),
            think_chars,
            raw_chars,
            clean_chars,
            len(recent_messages),
            len(tool_calls),
        )

        if tool_calls:
            allowed, _ = enforce_customer_tool_scope(tool_calls, customer_id)
            if not allowed:
                return {
                    "messages": [
                        AIMessage(
                            content=(
                                "I cannot access or modify orders for another customer account. "
                                f"You are signed in as {customer_id}; please ask about your own orders."
                            )
                        )
                    ]
                }
        elif not str(getattr(response, "content", "") or "").strip():
            done_reason = meta.get("done_reason")
            perf_logger.warning(
                "agent_node empty_reply done_reason=%s eval_tok=%s",
                done_reason,
                meta.get("eval_count"),
            )
            fallback = (
                "The assistant ran out of generation tokens while reasoning before finishing a tool call. "
                "Please try again or mention a specific Order ID (e.g., ORD_1001)."
                if done_reason == "length"
                else "The assistant returned an empty response. Please try asking again."
            )
            return {"messages": [AIMessage(content=fallback)]}
        return {"messages": [response]}

    def approval_gate(state: MessagesState) -> Command[Literal["tools", "agent_node"]]:
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        pending_actions = [
            {"name": call["name"], "args": call["args"], "id": call["id"]}
            for call in tool_calls
            if call["name"] in SENSITIVE_TOOLS
        ]

        # Pause execution before any sensitive database mutation occurs.
        decision = interrupt({"pending_actions": pending_actions})

        approved = decision is True or (
            isinstance(decision, str)
            and decision.strip().lower() in {"y", "yes", "true"}
        )
        if approved:
            return Command(goto="tools")

        rejected_messages = [
            ToolMessage(
                tool_call_id=call["id"],
                name=call["name"],
                content="Action rejected by human supervisor. Inform the customer politely.",
            )
            for call in tool_calls
        ]
        return Command(goto="agent_node", update={"messages": rejected_messages})

    tool_node = ToolNode(tools, handle_tool_errors=True)

    workflow = StateGraph(MessagesState)
    workflow.add_node("agent_node", agent_node)
    workflow.add_node("approval_gate", approval_gate)
    workflow.add_node("tools", tool_node)

    workflow.add_edge(START, "agent_node")
    workflow.add_conditional_edges(
        "agent_node",
        route_after_agent,
        {"approval_gate": "approval_gate", "tools": "tools", END: END},
    )
    workflow.add_edge("tools", "agent_node")

    return workflow.compile(checkpointer=get_checkpointer())


def _extract_pending_actions(result: dict, state_snapshot) -> list[dict]:
    """Extract pending HITL actions from either the invoke result or graph state."""
    interrupts = result.get("__interrupt__") or []
    if interrupts:
        payload = interrupts[0].value
        if isinstance(payload, dict):
            return payload.get("pending_actions", [])

    for task in getattr(state_snapshot, "tasks", ()) or ():
        for intr in getattr(task, "interrupts", ()) or ():
            payload = intr.value
            if isinstance(payload, dict):
                return payload.get("pending_actions", [])
    return []


async def get_pending_actions(graph, config: dict) -> list[dict]:
    """Return any pending HITL interrupt actions saved on a graph thread."""
    state_snapshot = await graph.aget_state(config)
    return _extract_pending_actions({}, state_snapshot)


async def _inspect_turn_result(
    graph, result: dict, config: dict
) -> tuple[str | None, list[dict]]:
    """Return (final_response, pending_actions) after invoking or resuming the graph."""
    state_snapshot = await graph.aget_state(config)
    has_interrupt = bool(result.get("__interrupt__")) or any(
        getattr(t, "interrupts", None) for t in (state_snapshot.tasks or ())
    )
    if has_interrupt:
        return None, _extract_pending_actions(result, state_snapshot)

    final_message = result["messages"][-1]
    return str(final_message.content), []


async def run_agent_turn(
    graph, user_input: str, config: dict
) -> tuple[str | None, list[dict]]:
    """Invoke the LangGraph agent for one user message and inspect for HITL interrupts."""
    t0 = time.perf_counter()
    result = await graph.ainvoke(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
    )
    out = await _inspect_turn_result(graph, result, config)
    perf_logger.info("run_agent_turn total_graph=%.3fs", time.perf_counter() - t0)
    return out


async def resume_agent_turn(
    graph, decision: str | bool, config: dict
) -> tuple[str | None, list[dict]]:
    """Resume an interrupted LangGraph turn with a supervisor approval decision."""
    t0 = time.perf_counter()
    result = await graph.ainvoke(Command(resume=decision), config=config)
    out = await _inspect_turn_result(graph, result, config)
    perf_logger.info("resume_agent_turn total_graph=%.3fs", time.perf_counter() - t0)
    return out
