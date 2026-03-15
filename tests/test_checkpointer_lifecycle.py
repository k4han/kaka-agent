from agent.core.checkpointer import HybridPostgresSaver


def test_hybrid_postgres_saver_exposes_async_close() -> None:
    # Shutdown flow relies on `hasattr(cp, "aclose")` to flush and release resources.
    assert hasattr(HybridPostgresSaver, "aclose")
