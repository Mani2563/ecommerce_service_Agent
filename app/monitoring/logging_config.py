import logging
import sys


def get_stderr_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Configure and return a stderr-only logger safe for MCP stdio transports."""
    logging.basicConfig(
        level=level,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    return logging.getLogger(name)
