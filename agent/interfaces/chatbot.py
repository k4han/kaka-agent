"""Chatbot Interface for Agent - Can be used with Gradio, Streamlit, etc."""

from typing import Generator, List, Optional, Tuple

from agent.interfaces.base import BaseInterface


class Chatbot(BaseInterface):
    """Chatbot interface for web UIs like Gradio or Streamlit.

    History được quản lý hoàn toàn bởi LangGraph checkpointer —
    không cần lưu riêng. Dùng get_thread_history() để lấy messages.
    """

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        recursion_limit: int = None,
        thread_id: Optional[str] = None,
    ):
        super().__init__(
            provider=provider,
            model=model,
            working_dir=working_dir,
            recursion_limit=recursion_limit,
            thread_id=thread_id,
        )

    def chat(self, message: str) -> str:
        """Send a message and get response"""
        result = self.invoke(message)
        return result["messages"][-1].content

    def chat_stream(self, message: str) -> Generator[str, None, None]:
        """Stream chat response"""
        for event in self.stream(message):
            content = event["messages"][-1].content
            if content:
                yield content

    def get_history(self) -> List[Tuple[str, str]]:
        """Get chat history as (user, assistant) tuples for Gradio UI.

        Lấy từ checkpointer state — không cần lưu riêng.
        """
        messages = self.get_thread_history()
        history = []
        i = 0
        while i < len(messages):
            msg = messages[i]
            if msg.type == "human":
                # Tìm assistant response tiếp theo (bỏ qua tool messages)
                assistant_content = ""
                for j in range(i + 1, len(messages)):
                    if messages[j].type == "ai" and messages[j].content:
                        assistant_content = messages[j].content
                    elif messages[j].type == "human":
                        break
                history.append((msg.content, assistant_content))
            i += 1
        return history

    def clear_history(self):
        """Clear chat history — tạo thread mới, history cũ vẫn trong DB."""
        self.new_thread()

    def run(self):
        """Run as simple console chatbot (for testing)"""
        print(f"🤖 Chatbot ready! (Provider: {self.provider})")
        print(f"Thread: {self.thread_id}")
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
                    print(f"History cleared. New thread: {self.thread_id}\n")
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
