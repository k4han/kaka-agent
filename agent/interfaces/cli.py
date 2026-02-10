"""Command Line Interface for Agent"""

import argparse
from typing import Optional

from agent.config import settings
from agent.interfaces.base import BaseInterface


class CLI(BaseInterface):
    """Command Line Interface for interacting with the agent"""

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        recursion_limit: int = None,
    ):
        super().__init__(
            provider=provider,
            model=model,
            working_dir=working_dir,
            recursion_limit=recursion_limit,
        )

    def run(self):
        """Run interactive CLI loop"""
        print(f"🤖 Agent đã sẵn sàng! (Provider: {self.provider})")
        print(f"📁 Working directory: {self.working_dir}")
        print("Nhập 'exit' hoặc 'q' để thoát.\n")

        try:
            while True:
                try:
                    user_input = input("User: ").strip()

                    if not user_input:
                        continue

                    if user_input.lower() in ["exit", "q", "quit"]:
                        print("Goodbye! 👋")
                        break

                    # Stream response
                    for event in self.stream(user_input):
                        event["messages"][-1].pretty_print()

                except KeyboardInterrupt:
                    print("\nGoodbye! 👋")
                    break
                except Exception as e:
                    print(f"❌ Error: {e}")
        finally:
            # Flush WAL → main DB trước khi thoát
            self._close_checkpointer()

    def _close_checkpointer(self):
        """Close checkpointer — flush WAL file về main DB."""
        from agent.core.checkpointer import HybridSqliteSaver

        cp = getattr(self.agent, "checkpointer", None)
        if cp and isinstance(cp, HybridSqliteSaver):
            cp.close()

    def process_single(self, message: str) -> str:
        """Process a single message and return response"""
        result = self.invoke(message)
        return result["messages"][-1].content


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description="LangGraph AI Agent CLI")
    parser.add_argument(
        "--provider",
        type=str,
        default=settings.default_provider,
        help="LLM provider (zai, openrouter, megallm, google)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Model name",
    )
    parser.add_argument(
        "--working-dir",
        type=str,
        default=".",
        help="Working directory for file operations",
    )
    parser.add_argument(
        "--recursion-limit",
        type=int,
        default=settings.recursion_limit,
        help="Recursion limit for agent",
    )
    return parser.parse_args()


def main():
    """CLI entry point"""
    args = parse_args()

    cli = CLI(
        provider=args.provider,
        model=args.model,
        working_dir=args.working_dir,
        recursion_limit=args.recursion_limit,
    )
    cli.run()


if __name__ == "__main__":
    main()
