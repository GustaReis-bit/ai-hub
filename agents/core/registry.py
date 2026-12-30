"""Descoberta e validação dos agentes instalados."""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil
from types import ModuleType

import agents
from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest
from agents.core.errors import AgentNotFound, ManifestError
from agents.core.tools import Toolbox

ORCHESTRATOR = "orchestrator"


class AgentRegistry:
    def __init__(self, toolbox: Toolbox) -> None:
        self._toolbox = toolbox
        self._agents: dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent) -> None:
        manifest = agent.manifest
        if manifest.slug in self._agents:
            raise ManifestError(f"Já existe um agente com o identificador '{manifest.slug}'.")
        for name in manifest.tools:
            tool = self._toolbox.get(name)
            if tool is None:
                raise ManifestError(f"{manifest.slug}: a ferramenta '{name}' não existe.")
            if tool.permission not in manifest.permissions:
                raise ManifestError(
                    f"{manifest.slug}: '{name}' exige a permissão '{tool.permission}', que não foi declarada."
                )
        self._agents[manifest.slug] = agent

    def discover(self, package: ModuleType = agents) -> AgentRegistry:
        """Registra todo subpacote que tenha um módulo `agent` com a variável `AGENT`."""
        for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda i: i.name):
            module_name = f"{package.__name__}.{info.name}.agent"
            if not info.ispkg or importlib.util.find_spec(module_name) is None:
                continue
            agent = getattr(importlib.import_module(module_name), "AGENT", None)
            if not isinstance(agent, BaseAgent):
                raise ManifestError(f"{module_name} precisa definir AGENT com uma instância de BaseAgent.")
            self.register(agent)
        return self

    def get(self, slug: str) -> BaseAgent:
        try:
            return self._agents[slug]
        except KeyError:
            raise AgentNotFound(f"O agente '{slug}' não existe.") from None

    def manifests(self) -> list[AgentManifest]:
        return [agent.manifest for agent in self._agents.values()]

    def __contains__(self, slug: str) -> bool:
        return slug in self._agents
