import argparse
import json
import logging
import sys
from pathlib import Path

from .config import Config
from .demo_data import seed_demo
from .errors import FinanceError
from .server import serve
from .service import FinanceService
from .store import JsonStore


def main(argv=None):
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(
        prog="finance-copilot",
        description="Personal finance copilot (educational, not financial advice)")
    ap.add_argument("--data", help="JSON data file (default: FINANCE_DATA "
                                   "or data/finance.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default=argparse.SUPPRESS,
                        help="JSON data file (default: FINANCE_DATA or "
                             "data/finance.json)")
    sub.add_parser("demo", parents=[common],
                   help="seed labelled fictional demo data and show insights")
    s = sub.add_parser("serve", parents=[common], help="run REST API + web UI")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--seed-demo", action="store_true")
    a = sub.add_parser("analytics", parents=[common])
    a.add_argument("--month", help="YYYY-MM (default: all time)")
    sub.add_parser("insights", parents=[common])
    sub.add_parser("accounts", parents=[common])
    sub.add_parser("net-worth", parents=[common])
    b = sub.add_parser("budgets", parents=[common])
    b.add_argument("--month")
    sub.add_parser("goals", parents=[common])
    sub.add_parser("recurring", parents=[common])
    t = sub.add_parser("transactions", parents=[common])
    t.add_argument("--category")
    t.add_argument("--month")
    for name, help_text in (
            ("create-account", "create an account from a JSON argument"),
            ("add-transaction", "add a transaction from a JSON argument"),
            ("set-budget", "set a monthly budget from a JSON argument"),
            ("create-goal", "create a savings goal from a JSON argument"),
            ("add-rule", "add a categorisation rule from a JSON argument"),
            ("what-if", "savings projection from a JSON argument")):
        p = sub.add_parser(name, parents=[common], help=help_text)
        p.add_argument("json")
    imp = sub.add_parser("import-csv", parents=[common],
                         help="import a CSV file (date,description,amount)")
    imp.add_argument("path")
    imp.add_argument("--account-id")
    args = ap.parse_args(argv)
    try:
        cfg = Config.from_env()
        if args.cmd == "serve":
            cfg = Config(host=args.host or cfg.host,
                         port=cfg.port if args.port is None else args.port,
                         data_path=args.data or cfg.data_path)
            serve(cfg, seed=args.seed_demo)
            return 0
        svc = FinanceService(JsonStore(args.data or cfg.data_path))
        if args.cmd == "demo":
            out = seed_demo(svc)
            if out.get("already_seeded"):
                print("Demo data already seeded in this data file; "
                      "use a fresh --data path to re-seed.")
            a = out["analytics"]
            print("Demo finances (fictional user):")
            print(f"  income={a['income']:,.0f} expenses={a['expenses']:,.0f} "
                  f"savings_rate={a['savings_rate_pct']}% "
                  f"net_worth={a['net_worth']:,.0f} "
                  f"transactions={a['transactions']}")
            print("\nInsights:")
            for insight in svc.insights()["insights"]:
                print(f"  [{insight['severity']}] {insight['message']}")
            print("\nAnalytics:")
            print(json.dumps(a, indent=2))
        elif args.cmd == "analytics":
            print(json.dumps(svc.analytics(args.month), indent=2))
        elif args.cmd == "insights":
            print(json.dumps(svc.insights(), indent=2))
        elif args.cmd == "accounts":
            print(json.dumps(svc.list_accounts(), indent=2))
        elif args.cmd == "net-worth":
            print(json.dumps(svc.net_worth(), indent=2))
        elif args.cmd == "budgets":
            print(json.dumps(svc.budget_status(args.month), indent=2))
        elif args.cmd == "goals":
            print(json.dumps(svc.list_goals(), indent=2))
        elif args.cmd == "recurring":
            print(json.dumps(svc.recurring(), indent=2))
        elif args.cmd == "transactions":
            print(json.dumps(svc.list_transactions(
                category=args.category, month=args.month), indent=2))
        elif args.cmd == "create-account":
            print(json.dumps(svc.create_account(json.loads(args.json)), indent=2))
        elif args.cmd == "add-transaction":
            print(json.dumps(svc.add_transaction(json.loads(args.json)), indent=2))
        elif args.cmd == "set-budget":
            print(json.dumps(svc.set_budget(json.loads(args.json)), indent=2))
        elif args.cmd == "create-goal":
            print(json.dumps(svc.create_goal(json.loads(args.json)), indent=2))
        elif args.cmd == "add-rule":
            print(json.dumps(svc.add_rule(json.loads(args.json)), indent=2))
        elif args.cmd == "what-if":
            print(json.dumps(svc.what_if(json.loads(args.json)), indent=2))
        elif args.cmd == "import-csv":
            text = Path(args.path).read_text(encoding="utf-8")
            print(json.dumps(svc.import_csv(text, args.account_id), indent=2))
        return 0
    except FinanceError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError:
        print("error: argument is not valid JSON", file=sys.stderr)
        return 2
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
