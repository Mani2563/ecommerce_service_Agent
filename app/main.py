import asyncio

from app.agents.support_agent import main as run_cli_support_agent


def main() -> None:
    """Run the ShopEase interactive AI support orchestrator from the app entrypoint."""
    asyncio.run(run_cli_support_agent())


if __name__ == "__main__":
    main()
