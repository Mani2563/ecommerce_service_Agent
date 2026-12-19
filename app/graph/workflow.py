import os
import re
import time
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_groq import ChatGroq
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

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "1024"))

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


def build_graph(tools: list):
    """Build and compile the async LangGraph StateGraph with HITL approval gate."""
    llm = ChatGroq(
        model=GROQ_MODEL,
        api_key=os.getenv("GROQ_API_KEY") or None,
        temperature=0,
        max_tokens=GROQ_MAX_TOKENS,
    )
    llm_with_tools = llm.bind_tools(tools)

    async def agent_node(state: MessagesState, config: RunnableConfig) -> dict:
        configurable = config.get("configurable", {})
        customer_id = configurable.get("customer_id", "UNKNOWN")
        customer_name = configurable.get("customer_name", "Customer")

        t_p0 = time.perf_counter()
        system_prompt = build_support_system_prompt(customer_id, customer_name)
        recent_messages = prepare_messages_for_llm(window_messages(state["messages"]))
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
        usage = getattr(response, "usage_metadata", None) or {}
        token_usage = meta.get("token_usage") or {}
        input_tokens = usage.get("input_tokens") or token_usage.get("prompt_tokens")
        output_tokens = usage.get("output_tokens") or token_usage.get("completion_tokens")
        finish_reason = meta.get("finish_reason")
        think_chars = len(
            (getattr(response, "additional_kwargs", {}) or {}).get("reasoning_content")
            or ""
        )
        tool_calls = getattr(response, "tool_calls", None) or []
        perf_logger.info(
            "agent_node model=%s prompt_build=%.4fs llm_total=%.3fs "
            "input_tok=%s output_tok=%s finish_reason=%s think_chars=%d "
            "raw_chars=%d clean_chars=%d msgs=%d tool_calls=%d",
            GROQ_MODEL,
            t_p1 - t_p0,
            t_llm1 - t_llm0,
            input_tokens,
            output_tokens,
            finish_reason,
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
            perf_logger.warning(
                "agent_node empty_reply finish_reason=%s output_tok=%s",
                finish_reason,
                output_tokens,
            )
            fallback = (
                "The assistant ran out of generation tokens while reasoning before finishing a tool call. "
                "Please try again or mention a specific Order ID (e.g., ORD_1001)."
                if finish_reason == "length"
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
