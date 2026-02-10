"""FastAPI REST API Interface for Agent"""

from typing import Optional
from uuid import uuid4

from agent.interfaces.base import BaseInterface


class APIAgent(BaseInterface):
    """API Agent wrapper for FastAPI.

    Dùng 1 compiled graph duy nhất, phân biệt conversation bằng thread_id
    trong config — đúng cách LangGraph thiết kế checkpointer.
    """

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

    def chat(self, message: str, thread_id: Optional[str] = None) -> dict:
        """Process a chat message.

        Args:
            message: Nội dung message
            thread_id: Thread ID. Nếu None, tạo thread mới.

        Returns:
            dict với response và thread_id
        """
        if thread_id:
            self.set_thread(thread_id)

        result = self.invoke(message)
        response = result["messages"][-1].content

        return {
            "response": response,
            "thread_id": self.thread_id,
        }

    def run(self):
        """Run is not applicable for API - use create_app()"""
        raise NotImplementedError("Use create_app() to get FastAPI app")


def create_app(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    working_dir: str = ".",
):
    """Create FastAPI application.

    Sử dụng 1 agent instance duy nhất, phân biệt conversation bằng thread_id
    thông qua checkpointer — thay vì tạo agent mới per thread (tốn RAM).

    Args:
        provider: LLM provider
        model: Model name
        working_dir: Working directory

    Returns:
        FastAPI app instance
    """
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.middleware.cors import CORSMiddleware
        from pydantic import BaseModel
    except ImportError:
        raise ImportError("Please install fastapi: pip install fastapi uvicorn")

    # Pydantic models for API
    class ChatRequestModel(BaseModel):
        message: str
        thread_id: Optional[str] = None

    class ChatResponseModel(BaseModel):
        response: str
        thread_id: str

    class HealthResponse(BaseModel):
        status: str
        provider: str
        working_dir: str

    class ThreadInfo(BaseModel):
        thread_id: str

    # Create app
    app = FastAPI(
        title="AI Agent API",
        description="LangGraph based AI agent REST API",
        version="0.1.0",
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Single agent instance — conversations distinguished by thread_id via checkpointer
    agent = APIAgent(
        provider=provider,
        model=model,
        working_dir=working_dir,
    )

    @app.get("/health", response_model=HealthResponse)
    async def health():
        """Health check endpoint"""
        return HealthResponse(
            status="ok",
            provider=provider or "default",
            working_dir=working_dir,
        )

    @app.post("/chat", response_model=ChatResponseModel)
    async def chat(request: ChatRequestModel):
        """Chat with the agent"""
        try:
            thread_id = request.thread_id or str(uuid4())
            result = agent.chat(request.message, thread_id=thread_id)

            return ChatResponseModel(
                response=result["response"],
                thread_id=result["thread_id"],
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/threads", response_model=ThreadInfo)
    async def create_thread():
        """Create a new conversation thread"""
        new_id = str(uuid4())
        return ThreadInfo(thread_id=new_id)

    @app.get("/threads/{thread_id}/history")
    async def get_thread_history(thread_id: str):
        """Get message history for a thread"""
        agent.set_thread(thread_id)
        messages = agent.get_thread_history()
        return {
            "thread_id": thread_id,
            "messages": [
                {"type": msg.type, "content": msg.content}
                for msg in messages
                if hasattr(msg, "content") and msg.content
            ],
        }

    return app


def run_server(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    working_dir: str = ".",
    host: str = "0.0.0.0",
    port: int = 8000,
):
    """Run the API server

    Args:
        provider: LLM provider
        model: Model name
        working_dir: Working directory
        host: Server host
        port: Server port
    """
    try:
        import uvicorn
    except ImportError:
        raise ImportError("Please install uvicorn: pip install uvicorn")

    app = create_app(provider=provider, model=model, working_dir=working_dir)
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
