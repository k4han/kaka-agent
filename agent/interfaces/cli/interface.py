import logging

from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)

class CliInterface(BaseInterface):
    """Command Line Interface (Terminal/Console) for Dev/Debug."""

    def __init__(self):
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Start CLI chat loop."""
        if self._running:
            return

        self._running = True
        logger.info("Starting CLI. Type 'exit' to quit.")

        # Implement a basic REPL loop placeholder
        print("🤖 Kaka-Agent CLI (Dev Mode). Type 'q' or 'exit' to quit.")

        while self._running:
            try:
                # This is async, blocking input needs thread executor in real implementation
                user_msg = input("You: ")
                if user_msg.lower() in ("q", "quit", "exit"):
                    break

                print(f"🤖 Waiting to process: {user_msg} ... (Full agent call not yet implemented)")
                # response = await self.facade.chat(user_msg, thread_id="cli-user")
                # print(f"Agent: {response}")
            except (KeyboardInterrupt, EOFError):
                break

        await self.stop()

    async def stop(self) -> None:
        """Stop CLI."""
        self._running = False
        logger.info("CLI interface closed.")
