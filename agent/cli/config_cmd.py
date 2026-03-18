"""CLI config subcommand — manage config via terminal.

Usage:
    agent config list [--show-secrets]
    agent config get <key>
    agent config set <key> <value>
    agent config reset <key>
    agent config export [--show-secrets]
    agent config import <file>
"""

import argparse
import json
import sys
from typing import Sequence

from agent.services.core.config_store import ConfigStore


def _get_store() -> ConfigStore:
    store = ConfigStore()
    store.migrate_from_legacy()
    store.bootstrap_defaults()
    return store


def _cmd_list(args) -> int:
    store = _get_store()
    if args.show_secrets:
        data = _get_all_unmasked(store)
    else:
        data = store.get_all()
    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


def _cmd_get(args) -> int:
    store = _get_store()
    value = store.get(args.key)
    if value is None:
        print(f"Key '{args.key}' not found", file=sys.stderr)
        return 1
    if isinstance(value, (dict, list)):
        print(json.dumps(value, indent=2, ensure_ascii=False))
    else:
        print(value)
    return 0


def _cmd_set(args) -> int:
    store = _get_store()
    raw = args.value
    # Try parse as JSON (for lists, dicts, booleans, numbers)
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        parsed = raw
    store.set(args.key, parsed)
    print(f"Set {args.key} = {parsed!r}")
    return 0


def _cmd_reset(args) -> int:
    store = _get_store()
    # Get default from settings
    from agent.config import settings
    val = settings
    try:
        for part in args.key.split("."):
            if hasattr(val, part):
                val = getattr(val, part)
            elif isinstance(val, dict) and part in val:
                val = val[part]
            else:
                raise AttributeError
    except (AttributeError, TypeError):
        print(f"No default found for '{args.key}'", file=sys.stderr)
        return 1

    if hasattr(val, "model_dump"):
        val = val.model_dump()
    store.set(args.key, val)
    print(f"Reset {args.key} to default: {val!r}")
    return 0


def _cmd_export(args) -> int:
    store = _get_store()
    if args.show_secrets:
        data = _get_all_unmasked(store)
    else:
        data = store.get_all()
    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


def _cmd_import(args) -> int:
    store = _get_store()
    try:
        with open(args.file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"Failed to read file: {e}", file=sys.stderr)
        return 1

    if not isinstance(data, dict):
        print("Import file must contain a JSON object", file=sys.stderr)
        return 1

    store.update(data)
    print(f"Imported config from {args.file}")
    return 0


def _get_all_unmasked(store: ConfigStore) -> dict:
    """Get entire config without masking sensitive values."""
    import sqlite3

    with sqlite3.connect(store._db_path) as conn:
        cursor = conn.execute("SELECT key, value FROM config ORDER BY key")
        rows = cursor.fetchall()

    result: dict = {}
    for key, json_value in rows:
        parts = key.split(".")
        current = result
        for part in parts[:-1]:
            if part not in current or not isinstance(current[part], dict):
                current[part] = {}
            current = current[part]
        current[parts[-1]] = json.loads(json_value)
    return result


def handle_config_command(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="agent config", description="Manage config")
    sub = parser.add_subparsers(dest="action")

    p_list = sub.add_parser("list", help="List all config")
    p_list.add_argument("--show-secrets", action="store_true", help="Show sensitive values")

    p_get = sub.add_parser("get", help="Get a config value")
    p_get.add_argument("key", help="Dot-notation key")

    p_set = sub.add_parser("set", help="Set a config value")
    p_set.add_argument("key", help="Dot-notation key")
    p_set.add_argument("value", help="Value (JSON or plain string)")

    p_reset = sub.add_parser("reset", help="Reset key to default")
    p_reset.add_argument("key", help="Dot-notation key")

    p_export = sub.add_parser("export", help="Export config as JSON")
    p_export.add_argument("--show-secrets", action="store_true", help="Include sensitive values")

    p_import = sub.add_parser("import", help="Import config from JSON file")
    p_import.add_argument("file", help="Path to JSON file")

    args = parser.parse_args(argv)

    handlers = {
        "list": _cmd_list,
        "get": _cmd_get,
        "set": _cmd_set,
        "reset": _cmd_reset,
        "export": _cmd_export,
        "import": _cmd_import,
    }

    handler = handlers.get(args.action)
    if not handler:
        parser.print_help()
        return 1
    return handler(args)
