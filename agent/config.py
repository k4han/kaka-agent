"""Backward-compat shim — config moved to agent.config package (agent/config/).

NOTE: Python resolves 'agent.config' to the config/ package directory when both
config.py and config/ exist. This file is kept only as a marker; it is shadowed
by agent/config/__init__.py at runtime.
"""
