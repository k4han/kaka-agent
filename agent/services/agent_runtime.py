"""Shared runtime access for agent facade instances."""

from pathlib import Path
from typing import Dict

from agent.core.facade import AgentFacade
from agent.instructions import AgentType
from agent.services.config_store import ConfigStore


class AgentRuntimeProvider:
    """Provide shared AgentFacade instances for the application."""

    def __init__(self, config_store: ConfigStore):
        self._config_store = config_store
        self._facades: Dict[AgentType, AgentFacade] = {}

    def _get_defaults(self) -> tuple[str | None, str | None, str]:
        default_model = (
            self._config_store.get("agent.default_model")
            or self._config_store.get("default_model")
        )
        default_provider = (
            self._config_store.get("agent.default_provider")
            or self._config_store.get("default_provider")
        )
        if not default_provider and isinstance(default_model, str) and "/" in default_model:
            default_provider = default_model.split("/", 1)[0]

        raw_working_dir = (
            self._config_store.get("agent.working_dir")
            or self._config_store.get("working_dir")
            or str(Path.home() / "kaka-agent")
        )
        # Resolve working_dir with proper path handling for both Unix-style (~) and Windows paths
        working_dir = Path(raw_working_dir)
        # Expand user home directory (~) first
        if str(raw_working_dir).startswith("~"):
            working_dir = working_dir.expanduser()
        # Then resolve to absolute path
        working_dir = working_dir.resolve()
        return default_provider, default_model, str(working_dir)

    def get_facade(self, agent_type: AgentType = AgentType.CODING) -> AgentFacade:
        if agent_type not in self._facades:
            provider, model, working_dir = self._get_defaults()
            self._facades[agent_type] = AgentFacade(
                provider=provider,
                model=model,
                working_dir=working_dir,
                agent_type=agent_type,
            )
        return self._facades[agent_type]

    def get_default_facade(self) -> AgentFacade:
        return self.get_facade()

    async def aclose(self) -> None:
        closed_ids: set[int] = set()
        for facade in self._facades.values():
            checkpointer = getattr(getattr(facade, "agent", None), "checkpointer", None)
            if checkpointer is None or not hasattr(checkpointer, "aclose"):
                continue
            if id(checkpointer) in closed_ids:
                continue
            await checkpointer.aclose()
            closed_ids.add(id(checkpointer))
