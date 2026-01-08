"""Chatbot Interface for Agent - Can be used with Gradio, Streamlit, etc."""

from dataclasses import dataclass, field
from typing import Generator, List, Optional, Tuple

from agent.interfaces.base import BaseInterface


@dataclass
class Message:
    """Chat message"""
    role: str  # "user" or "assistant"
    content: str


@dataclass
class ChatHistory:
    """Chat history manager"""
    messages: List[Message] = field(default_factory=list)

    def add_user_message(self, content: str):
        self.messages.append(Message(role="user", content=content))

    def add_assistant_message(self, content: str):
        self.messages.append(Message(role="assistant", content=content))

    def get_history(self) -> List[Tuple[str, str]]:
        """Get history as list of (user, assistant) tuples for Gradio"""
        history = []
        for i in range(0, len(self.messages) - 1, 2):
            if i + 1 < len(self.messages):
                user_msg = self.messages[i].content if self.messages[i].role == "user" else ""
                assistant_msg = self.messages[i + 1].content if self.messages[i + 1].role == "assistant" else ""
                history.append((user_msg, assistant_msg))
        return history

    def clear(self):
        self.messages = []


class Chatbot(BaseInterface):
    """Chatbot interface for web UIs like Gradio or Streamlit"""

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
        self.history = ChatHistory()

    def chat(self, message: str) -> str:
        """Send a message and get response"""
        self.history.add_user_message(message)

        result = self.invoke(message)
        response = result["messages"][-1].content

        self.history.add_assistant_message(response)
        return response

    def chat_stream(self, message: str) -> Generator[str, None, None]:
        """Stream chat response"""
        self.history.add_user_message(message)

        full_response = ""
        for event in self.stream(message):
            content = event["messages"][-1].content
            if content:
                full_response = content
                yield content

        self.history.add_assistant_message(full_response)

    def get_history(self) -> List[Tuple[str, str]]:
        """Get chat history for UI"""
        return self.history.get_history()

    def clear_history(self):
        """Clear chat history"""
        self.history.clear()
        # Reset thread_id to start fresh conversation
        self.thread_id = str(int(self.thread_id) + 1)

    def run(self):
        """Run as simple console chatbot (for testing)"""
        print(f"🤖 Chatbot ready! (Provider: {self.provider})")
        print("Type 'quit' to exit, 'clear' to clear history.\n")

        while True:
            try:
                user_input = input("You: ").strip()

                if not user_input:
                    continue

                if user_input.lower() == "quit":
                    break

                if user_input.lower() == "clear":
                    self.clear_history()
                    print("History cleared.\n")
                    continue

                response = self.chat(user_input)
                print(f"Bot: {response}\n")

            except KeyboardInterrupt:
                break

    # Gradio integration helpers
    def gradio_chat(self, message: str, history: List[Tuple[str, str]]) -> str:
        """Gradio chat interface compatible method"""
        return self.chat(message)

    def create_gradio_interface(self):
        """Create a Gradio ChatInterface"""
        try:
            import gradio as gr

            return gr.ChatInterface(
                fn=self.gradio_chat,
                title="🤖 AI Agent",
                description=f"Provider: {self.provider} | Working dir: {self.working_dir}",
                examples=["Hello!", "What can you do?"],
                retry_btn=None,
                undo_btn=None,
            )
        except ImportError:
            raise ImportError("Please install gradio: pip install gradio")
