"""Entry point: python -m agent"""

import asyncio
import concurrent.futures.thread
import logging
import sys
import threading
from contextlib import suppress

# Windows: SelectorEventLoop is required for psycopg async and asyncio signal compat
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from agent.app import run_agent_managed

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def main() -> int:
    """Synchronous entry point for the CLI."""
    if len(sys.argv) > 1 and sys.argv[1] == "config":
        from agent.cli.config_cmd import handle_config_command
        return handle_config_command(sys.argv[2:])

    from agent.cli.setup_wizard import needs_setup, run_setup_wizard
    from agent.services.core.config_store import ConfigStore as _CS
    _setup_store = _CS()
    _setup_store.migrate_from_legacy()
    _setup_store.bootstrap_defaults()
    if needs_setup(_setup_store):
        run_setup_wizard(_setup_store)
    del _setup_store

    exit_code = 0
    try:
        run_agent_managed()
    except asyncio.CancelledError:
        exit_code = 0
    except KeyboardInterrupt:
        exit_code = 0
    except Exception:
        logger.exception("Unhandled error in main")
        exit_code = 1
    finally:
        with suppress(Exception):
            concurrent.futures.thread._python_exit()

        for t in threading.enumerate():
            if t is threading.main_thread() or not t.is_alive() or t.daemon:
                continue
            with suppress(Exception):
                t.join(timeout=0.3)

        alive_non_daemon = [
            t for t in threading.enumerate()
            if t is not threading.main_thread() and t.is_alive() and not t.daemon
        ]
        if alive_non_daemon:
            names = ", ".join(t.name for t in alive_non_daemon)
            logger.warning(
                "Force-exiting process due to lingering non-daemon thread(s): %s",
                names,
            )
            import os
            os._exit(exit_code)

    logger.info("Process exiting with code %d", exit_code)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
