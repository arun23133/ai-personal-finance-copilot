"""AI personal finance copilot (stdlib only).

Accounts, transaction import with explainable categorisation, budgets
with alerts, recurring detection, savings goals, net worth,
deterministic insights and what-if projections. Educational tool
only — not financial advice.
"""
from .categorise import categorise
from .projection import months_to_goal, project_savings
from .service import FinanceService

__version__ = "1.0.0"
__all__ = ["FinanceService", "categorise", "project_savings",
           "months_to_goal", "__version__"]
