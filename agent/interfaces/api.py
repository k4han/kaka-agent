"""FastAPI REST API Interface for Agent"""

from dataclasses import dataclass
from typing import Optional

from agent.interfaces.base import BaseInterface


@dataclass
class ChatRequest:
    """Chat request model"""
    message: str
    thread_id: Optional[str] = None


@dataclass
class ChatResponse:
    """Chat response model"""
    response: str
    thread_id: str


class APIAgent(BaseInterface):
    """API Agent wrapper for FastAPI"""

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
        self._sessions = {}

    def chat(self, message: str, thread_id: Optional[str] = None) -> ChatResponse:
        """Process a chat message"""
        if thread_id:
            self.thread_id = thread_id

        result = self.invoke(message)
        response = result["messages"][-1].content

        return ChatResponse(
            response=response,
            thread_id=self.thread_id
        )

    def run(self):
        """Run is not applicable for API - use create_app()"""
        raise NotImplementedError("Use create_app() to get FastAPI app")


def create_app(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    working_dir: str = ".",
):
    """Create FastAPI application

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

    # Agent instances per thread
    agents = {}

    def get_agent(thread_id: str = "default") -> APIAgent:
        if thread_id not in agents:
            agents[thread_id] = APIAgent(
                provider=provider,
                model=model,
                working_dir=working_dir,
            )
            agents[thread_id].thread_id = thread_id
        return agents[thread_id]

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
            thread_id = request.thread_id or "default"
            agent = get_agent(thread_id)

            result = agent.chat(request.message, thread_id)

            return ChatResponseModel(
                response=result.response,
                thread_id=result.thread_id,
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.delete("/sessions/{thread_id}")
    async def delete_session(thread_id: str):
        """Delete a chat session"""
        if thread_id in agents:
            del agents[thread_id]
            return {"status": "deleted", "thread_id": thread_id}
        raise HTTPException(status_code=404, detail="Session not found")

    @app.get("/sessions")
    async def list_sessions():
        """List active sessions"""
        return {"sessions": list(agents.keys())}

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
