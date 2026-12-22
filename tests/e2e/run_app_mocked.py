"""Test-only FastAPI launcher that mocks ChatGroq so E2E tests never call Groq API."""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import uvicorn
from langchain_core.messages import AIMessage

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


class _MockBoundGroq:
    async def ainvoke(self, messages: list):
        last_text = getattr(messages[-1], "content", "") if messages else ""
        return AIMessage(
            content=f"[Mocked Groq reply] I received your request: {last_text}"
        )


import app.graph.workflow as wf  # noqa: E402

_mock_llm_instance = MagicMock()
_mock_llm_instance.bind_tools.return_value = _MockBoundGroq()
wf.ChatGroq = MagicMock(return_value=_mock_llm_instance)  # type: ignore[misc]

from app.api.server import app  # noqa: E402


if __name__ == "__main__":
    port = int(os.getenv("TEST_API_PORT", "8000"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
