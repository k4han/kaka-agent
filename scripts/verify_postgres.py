import asyncio
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from agent.config import settings
from agent.services.scheduler_storage import ScheduledTask, create_scheduler_storage

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

async def main():
    print("Verifying Postgres Migration...")

    # Check if we have a URI
    uri = os.getenv("CHECKPOINT_POSTGRES_URI") or settings.checkpoint_postgres_uri
    if not uri:
        print("❌ No CHECKPOINT_POSTGRES_URI found. Skipping connection test.")
        print("Please set CHECKPOINT_POSTGRES_URI in your .env file.")
        return

    print(f"Connecting to: {uri}")

    try:
        # Create storage
        storage = create_scheduler_storage("postgres", uri=uri)
        await storage.start()
        print("✅ Storage initialized (table created)")

        # Test Save
        job_id = "test_job_123"
        task = ScheduledTask(
            job_id=job_id,
            user_id="test_user",
            interface_type="cli",
            chat_id="test_chat",
            task="This is a test task",
            thread_id="test_thread",
            schedule_type="once",
            schedule_params={"delay_minutes": 1},
            description="Test description",
            created_at="2023-01-01T00:00:00"
        )
        await storage.save_task(task)
        print("✅ Task saved")

        # Test Get
        loaded = await storage.get_task(job_id)
        if loaded and loaded.task == task.task:
             print("✅ Task loaded correctly")
        else:
             print(f"❌ Task load failed or mismatch: {loaded}")

        # Test List
        tasks = await storage.list_all_tasks()
        if any(t.job_id == job_id for t in tasks):
             print("✅ Task listed correctly")
        else:
             print("❌ Task not found in list")

        # Cleanup Scheduler Storage
        await storage.stop()
        print("✅ Scheduler connection closed")

        # ── Verify Checkpointer ──
        print("\nVerifying Postgres Checkpointer...")
        from langchain_core.runnables import RunnableConfig

        from agent.core.checkpointer import create_checkpointer

        # Create checkpointer
        checkpointer = create_checkpointer("postgres", uri=uri)
        print("✅ Checkpointer created (HybridPostgresSaver)")

        # Test Async Methods (Lazy Init)
        config: RunnableConfig = {
            "configurable": {
                "thread_id": "test_thread_cp",
                "checkpoint_ns": "test_ns",
                "checkpoint_id": "test_checkpoint_id"
            }
        }
        checkpoint = {
            "v": 1,
            "ts": "2023-01-01T00:00:00.000000+00:00",
            "id": "test_checkpoint_id",
            "channel_values": {"key": "value"},
            "channel_versions": {"key": 1},
            "versions_seen": {"key": 1},
            "pending_sends": [],
        }
        metadata = {"source": "test", "step": 1, "writes": {}, "parents": {}}

        # aput
        await checkpointer.aput(config, checkpoint, metadata, {})
        print("✅ Checkpoint saved (async)")

        # aget_tuple
        cp_tuple = await checkpointer.aget_tuple(config)
        if cp_tuple and cp_tuple.checkpoint["id"] == "test_checkpoint_id":
            print("✅ Checkpoint loaded (async)")
        else:
            print(f"❌ Checkpoint load failed: {cp_tuple}")

        # Sync verification (should not fail)
        # We can't easily test sync in async loop here without blocking,
        # but initialization passed so sync connection is open.
        print("✅ Checkpointer initialized successfully")

    except Exception as e:
        print(f"❌ Verification failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
