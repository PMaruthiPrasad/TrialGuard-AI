"""Explicit tool definitions and per-agent access control.

Two things matter here:

* Every tool is an ordinary typed Python function. The model chooses *which* tool to
  call and with what arguments; it never supplies code, SQL, a shell command or a
  filesystem path. There is no eval, no dynamic import and no query string built
  from model output.
* Access is an allowlist, not a convention. If an agent asks for a tool it is not
  entitled to, the call is refused and recorded - it is not executed.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.llm.base import ToolSchema
from app.schemas.enums import AgentName


class ToolAccessDenied(PermissionError):
    """Raised when an agent requests a tool outside its allowlist."""


class ToolNotFound(KeyError):
    pass


ToolHandler = Callable[..., Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler

    def to_schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name, description=self.description, parameters=self.parameters
        )


# Which agent may call which tool. Nothing outside this table is reachable.
AGENT_TOOL_ALLOWLIST: dict[str, tuple[str, ...]] = {
    AgentName.PLANNER: ("get_document_metadata",),
    AgentName.DOCUMENT_EVIDENCE: (
        "search_documents",
        "get_document_chunk",
        "get_document_metadata",
    ),
    AgentName.IMPACT_ANALYST: ("search_documents", "get_document_chunk"),
    AgentName.RISK_ANALYST: ("search_documents", "get_document_chunk"),
    AgentName.EVIDENCE_VALIDATOR: (
        "validate_evidence",
        "run_deterministic_check",
        "get_document_chunk",
    ),
    # The final reviewer synthesises from the already-validated payload. Giving it
    # retrieval would let it introduce evidence the validator never checked.
    AgentName.FINAL_REVIEWER: (),
}


class ToolRegistry:
    """Holds tool specs and enforces the allowlist on every dispatch."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise ToolNotFound(name)
        return self._tools[name]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def allowed_for(self, agent_name: str) -> tuple[str, ...]:
        return AGENT_TOOL_ALLOWLIST.get(agent_name, ())

    def schemas_for(self, agent_name: str) -> list[ToolSchema]:
        return [
            self._tools[name].to_schema()
            for name in self.allowed_for(agent_name)
            if name in self._tools
        ]

    def is_allowed(self, agent_name: str, tool_name: str) -> bool:
        return tool_name in self.allowed_for(agent_name)

    async def dispatch(
        self, agent_name: str, tool_name: str, arguments: dict[str, Any], context: Any
    ) -> dict[str, Any]:
        """Execute a tool on behalf of an agent, enforcing the allowlist first."""
        if not self.is_allowed(agent_name, tool_name):
            raise ToolAccessDenied(
                f"Agent '{agent_name}' is not permitted to call '{tool_name}'. "
                f"Permitted: {', '.join(self.allowed_for(agent_name)) or 'none'}"
            )
        spec = self.get(tool_name)
        return await spec.handler(context=context, **arguments)


def build_registry() -> ToolRegistry:
    """Assemble the registry. Imported lazily to avoid a circular import."""
    from app.tools.document_tools import DOCUMENT_TOOLS
    from app.tools.validation_tools import VALIDATION_TOOLS

    registry = ToolRegistry()
    for spec in (*DOCUMENT_TOOLS, *VALIDATION_TOOLS):
        registry.register(spec)
    return registry
