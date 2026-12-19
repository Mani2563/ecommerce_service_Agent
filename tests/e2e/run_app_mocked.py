"""Test-only Streamlit launcher that mocks ChatGroq so E2E tests never call Groq API."""

import runpy
import sys
from pathlib import Path
from unittest.mock import MagicMock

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

runpy.run_path(str(PROJECT_ROOT / "frontend" / "app.py"), run_name="__main__")
