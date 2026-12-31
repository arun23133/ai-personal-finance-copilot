"""Run the finance copilot over labelled DEMO (fictional) data.
Usage: python examples/demo.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finance_copilot import FinanceService
from finance_copilot.demo_data import seed_demo

svc = FinanceService()
out = seed_demo(svc)
a = out["analytics"]
print(f"income={a['income']:,.0f} expenses={a['expenses']:,.0f} "
      f"savings_rate={a['savings_rate_pct']}% net_worth={a['net_worth']:,.0f}")
for insight in svc.insights()["insights"]:
    print(f"[{insight['severity']}] {insight['message']}")
print(json.dumps(a, indent=2))
