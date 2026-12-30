"""Ferramentas disponíveis. Um agente só usa as que declarar no manifesto."""

from agents.core.tools import Toolbox
from agents.tools import code_analysis, finance, sandbox, workspace


def default_toolbox() -> Toolbox:
    return Toolbox([*workspace.TOOLS, *code_analysis.TOOLS, *sandbox.TOOLS, *finance.TOOLS])
