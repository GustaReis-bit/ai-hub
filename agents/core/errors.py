"""Erros do sistema de agentes. `code` é estável; a mensagem é exibida ao usuário."""

from __future__ import annotations


class AgentSystemError(Exception):
    code = "agent_error"


class AgentNotFound(AgentSystemError):
    code = "agent_not_found"


class AgentDisabled(AgentSystemError):
    code = "agent_disabled"


class PermissionDenied(AgentSystemError):
    code = "permission_denied"


class BudgetExceeded(AgentSystemError):
    code = "budget_exceeded"


class ManifestError(AgentSystemError):
    code = "invalid_manifest"


class ToolError(AgentSystemError):
    """Falha esperada de uma ferramenta. Volta ao modelo para que ele se corrija."""

    code = "tool_error"


class LLMError(AgentSystemError):
    code = "llm_error"


class LLMUnavailable(LLMError):
    code = "llm_unavailable"


class LLMTimeout(LLMError):
    code = "llm_timeout"


class ModelNotSelected(LLMError):
    code = "model_not_selected"


class ModelNotFound(LLMError):
    code = "model_not_found"
