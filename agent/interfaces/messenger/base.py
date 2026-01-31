"""Base Messenger Bot - Abstract base class for all messenger bots"""

from abc import ABC, abstractmethod
from typing import Optional

from agent.config import settings
from agent.core import create_agent
from agent.services.bot_manager import get_bot_manager


class BaseMessengerBot(ABC):
    """Abstract base class for messenger bot implementations.
    
    Provides common functionality for all messenger bots:
    - Agent creation and management
    - Message processing
    - Session isolation per user
    
    Subclasses must implement:
    - start(): Start the bot
    - stop(): Stop the bot
    - _send_message(): Send message to user
    """
    
    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        recursion_limit: Optional[int] = None,
    ):
        """Initialize BaseMessengerBot.
        
        Args:
            provider: LLM provider
            model: Model name
            working_dir: Working directory for file operations
            recursion_limit: Max recursion for agent
        """
        self.provider = provider or settings.default_provider
        self.model = model
        self.working_dir = working_dir
        self.recursion_limit = recursion_limit or settings.recursion_limit
        
        # Create shared agent
        self._agent = create_agent(
            provider=self.provider,
            model=self.model,
            root_dir=self.working_dir,
        )
        
        # Bot manager reference
        self._bot_manager = get_bot_manager()
        
        # Bot name for identification
        self._bot_name: str = "base"
    
    def _get_config(self, thread_id: str) -> dict:
        """Get runnable config for a specific thread.
        
        Args:
            thread_id: Unique identifier for the conversation
            
        Returns:
            Config dictionary
        """
        return {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": self.recursion_limit,
        }
    
    async def process_message(self, message: str, user_id: str) -> str:
        """Process a message from a user.
        
        Args:
            message: User's message
            user_id: Unique user identifier (used as thread_id)
            
        Returns:
            Agent's response
        """
        from langchain_core.messages import HumanMessage
        
        try:
            result = self._agent.invoke(
                {
                    "messages": [HumanMessage(content=message)],
                    "working_dir": self.working_dir,
                },
                config=self._get_config(user_id),
            )
            
            # Increment message count
            self._bot_manager.increment_message_count(self._bot_name)
            
            # Get last message content
            response = result["messages"][-1].content
            return response
            
        except Exception as e:
            return f"❌ Error: {str(e)}"
    
    @abstractmethod
    async def start(self) -> None:
        """Start the bot. Must be implemented by subclasses."""
        pass
    
    @abstractmethod
    async def stop(self) -> None:
        """Stop the bot. Must be implemented by subclasses."""
        pass
    
    @abstractmethod
    async def _send_message(self, user_id: str, message: str) -> None:
        """Send a message to a user. Must be implemented by subclasses.
        
        Args:
            user_id: User identifier
            message: Message to send
        """
        pass
