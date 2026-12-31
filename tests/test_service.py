import math
import unittest
from datetime import date, timedelta

from finance_copilot import FinanceService
from finance_copilot.demo_data import seed_demo
from finance_copilot.errors import ConflictError, NotFoundError, \
    ValidationError
from finance_copilot.store import JsonStore

TODAY = date.today()
MONTH = TODAY.strftime("%Y-%m")


def d(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


def make_account(svc, name="Checking (fictional)", **over):
    payload = {"name": name, "type": "checking", "opening_balance": 10000}
    payload.update(over)
    return svc.create_account(payload)


def add(svc, account_id, description, amount, when=None, **over):
    payload = {"account_id": account_id, "date": when or d(0),
               "description": description, "amount": amount}
    payload.update(over)
    return svc.add_transaction(payload)


class TestAccounts(unittest.TestCase):
    def setUp(self):
        self.svc = FinanceService()

    def test_balance_and_net_worth(self):
        checking = make_account(self.svc)
        savings = make_account(self.svc, "Savings (fictional)",
                               type="savings", opening_balance=50000)
        card = make_account(self.svc, "Card (fictional)",
                            type="credit_card", opening_balance=-8000)
        add(self.svc, checking["id"], "Salary credit", 90000)
        add(self.svc, checking["id"], "Rent payment", -25000)
        worth = self.svc.net_worth()
        self.assertEqual(worth["assets"], 10000 + 65000 + 50000)
        self.assertEqual(worth["liabilities"], -8000)
        self.assertEqual(worth["net_worth"], worth["assets"] - 8000)
        self.assertTrue(card["is_liability"])
        self.assertFalse(savings["is_liability"])

    def test_duplicate_account_and_bad_type(self):
        make_account(self.svc)
        with self.assertRaises(ConflictError):
            make_account(self.svc)
        with self.assertRaises(ValidationError):
            make_account(self.svc, "X", type="vault")

    def test_account_validation(self):
        for bad in ({"opening_balance": True}, {"opening_balance": math.nan},
                    {"currency": "RUPEES"}):
            with self.assertRaises(ValidationError):
                make_account(self.svc, "Other (fictional)", **bad)


class TestTransactions(unittest.TestCase):
    def setUp(self):
        self.svc = FinanceService()
        self.account = make_account(self.svc)

    def test_add_auto_categorises_with_reason(self):
        txn = add(self.svc, self.account["id"], "Netflix subscription", -649)
        self.assertEqual(txn["category"], "subscriptions")
        self.assertIn("netflix", txn["category_reason"])

    def test_explicit_category_kept(self):
        txn = add(self.svc, self.account["id"], "Netflix subscription", -649,
                  category="Entertainment")
        self.assertEqual(txn["category"], "entertainment")

    def test_transaction_validation(self):
        cases = ({"amount": 0}, {"amount": True}, {"amount": math.inf},
                 {"date": "31-12-2026"}, {"description": ""})
        for bad in cases:
            payload = {"account_id": self.account["id"], "date": d(0),
                       "description": "Test", "amount": -100}
            payload.update(bad)
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.svc.add_transaction(payload)
        with self.assertRaises(NotFoundError):
            add(self.svc, "ACC-9999", "Test", -100)

    def test_import_dedupes_and_reports_errors(self):
        rows = [
            {"account_id": self.account["id"], "date": d(-1),
             "description": "Salary credit", "amount": 90000},
            {"account_id": self.account["id"], "date": d(-1),
             "description": "Salary credit", "amount": 90000},
            {"account_id": self.account["id"], "date": "bad",
             "description": "Broken", "amount": -5},
            {"account_id": self.account["id"], "date": d(-2),
             "description": "Uber ride", "amount": -300},
        ]
        result = self.svc.import_transactions(rows)
        self.assertEqual(result["imported"], 2)
        self.assertEqual(result["skipped_duplicates"], 1)
        self.assertEqual(len(result["errors"]), 1)
        again = self.svc.import_transactions(rows)
        self.assertEqual(again["imported"], 0)

    def test_import_csv(self):
        csv_text = ("date,description,amount\n"
                    f"{d(-1)},Salary credit,90000\n"
                    f"{d(-1)},Netflix subscription,-649\n"
                    f"{d(-1)},Broken row,not-a-number\n")
        result = self.svc.import_csv(csv_text, self.account["id"])
        self.assertEqual(result["imported"], 2)
        self.assertEqual(len(result["errors"]), 1)

    def test_import_csv_bad_header(self):
        with self.assertRaises(ValidationError):
            self.svc.import_csv("foo,bar\n1,2", self.account["id"])

    def test_custom_rule_and_recategorise(self):
        txn = add(self.svc, self.account["id"], "Chai Point visit", -200)
        self.assertEqual(txn["category"], "uncategorised")
        self.svc.add_rule({"keyword": "chai point", "category": "dining"})
        result = self.svc.recategorise()
        self.assertEqual(result["changed"], 1)
        stored = self.svc.list_transactions()[0]
        self.assertEqual(stored["category"], "dining")
        with self.assertRaises(ConflictError):
            self.svc.add_rule({"keyword": "chai point", "category": "x"})

    def test_list_filters(self):
        add(self.svc, self.account["id"], "Netflix subscription", -649)
        add(self.svc, self.account["id"], "Salary credit", 90000)
        self.assertEqual(
            len(self.svc.list_transactions(category="subscriptions")), 1)
        self.assertEqual(len(self.svc.list_transactions(month=MONTH)), 2)
        with self.assertRaises(ValidationError):
            self.svc.list_transactions(month="2026-13")


class TestBudgetsGoalsRecurring(unittest.TestCase):
    def setUp(self):
        self.svc = FinanceService()
        self.account = make_account(self.svc)

    def test_budget_warning_and_over(self):
        self.svc.set_budget({"category": "dining", "monthly_limit": 1000})
        add(self.svc, self.account["id"], "Zomato restaurant order", -850)
        status = self.svc.budget_status(MONTH)
        self.assertEqual(status["budgets"][0]["status"], "warning")
        self.assertEqual(len(status["alerts"]), 1)
        add(self.svc, self.account["id"], "Swiggy restaurant order", -300)
        status = self.svc.budget_status(MONTH)
        self.assertEqual(status["budgets"][0]["status"], "over")
        self.assertLess(status["budgets"][0]["remaining"], 0)

    def test_budget_validation_and_delete(self):
        with self.assertRaises(ValidationError):
            self.svc.set_budget({"category": "dining", "monthly_limit": 0})
        self.svc.set_budget({"category": "dining", "monthly_limit": 1000})
        self.assertEqual(self.svc.delete_budget("dining"),
                         {"deleted": "dining"})
        with self.assertRaises(NotFoundError):
            self.svc.delete_budget("dining")

    def test_goal_progress_and_required_monthly(self):
        goal = self.svc.create_goal({
            "name": "Emergency (fictional)", "target_amount": 120000,
            "saved_amount": 60000, "deadline": d(182)})
        self.assertEqual(goal["progress_pct"], 50.0)
        self.assertAlmostEqual(goal["required_monthly"], 10000, delta=200)
        updated = self.svc.contribute_goal(goal["id"], {"amount": 60000})
        self.assertTrue(updated["achieved"])
        with self.assertRaises(NotFoundError):
            self.svc.contribute_goal("GOAL-9999", {"amount": 1})

    def test_recurring_monthly_detection(self):
        for offset in (-62, -32, -2):
            add(self.svc, self.account["id"], "Netflix subscription", -649,
                when=d(offset))
        add(self.svc, self.account["id"], "One-off shopping", -5000)
        recurring = self.svc.recurring()
        self.assertEqual(len(recurring), 1)
        self.assertEqual(recurring[0]["cadence"], "monthly")
        self.assertEqual(recurring[0]["typical_amount"], 649)
        self.assertGreater(recurring[0]["next_expected"], d(0))

    def test_recurring_ignores_variable_amounts(self):
        for offset, amount in ((-62, -100), (-32, -900), (-2, -300)):
            add(self.svc, self.account["id"], "Random shop", amount,
                when=d(offset))
        self.assertEqual(self.svc.recurring(), [])


class TestAnalyticsInsightsDemo(unittest.TestCase):
    def test_analytics_maths(self):
        svc = FinanceService()
        account = make_account(svc)
        add(svc, account["id"], "Salary credit", 100000)
        add(svc, account["id"], "Rent payment", -30000)
        add(svc, account["id"], "BigBasket grocery", -10000)
        a = svc.analytics(MONTH)
        self.assertEqual(a["income"], 100000)
        self.assertEqual(a["expenses"], 40000)
        self.assertEqual(a["savings_rate_pct"], 60.0)
        self.assertEqual(a["spending_by_category"][0]["category"], "housing")
        self.assertIn("not financial advice", a["disclaimer"])

    def test_insights_explainable(self):
        svc = FinanceService()
        account = make_account(svc)
        svc.set_budget({"category": "dining", "monthly_limit": 500})
        add(svc, account["id"], "Salary credit", 50000)
        add(svc, account["id"], "Zomato restaurant order", -900)
        add(svc, account["id"], "Mystery debit", -100)
        out = svc.insights()
        rules = {i["rule"] for i in out["insights"]}
        self.assertIn("budget_over", rules)
        self.assertIn("uncategorised_transactions", rules)
        for insight in out["insights"]:
            self.assertTrue(insight["message"])
            self.assertIn("evidence", insight)
        self.assertIn("not financial advice", out["disclaimer"])

    def test_demo_seed(self):
        svc = FinanceService()
        out = seed_demo(svc)
        self.assertFalse(out["already_seeded"])
        a = out["analytics"]
        self.assertEqual(a["transactions"], 55)
        self.assertGreater(a["income"], a["expenses"])
        self.assertGreater(a["net_worth"], 0)
        recurring = svc.recurring()
        self.assertTrue(any(r["category"] == "subscriptions"
                            for r in recurring))
        self.assertEqual(len(svc.list_goals()), 2)
        again = seed_demo(svc)
        self.assertTrue(again["already_seeded"])

    def test_what_if_with_goal(self):
        svc = FinanceService()
        result = svc.what_if({"monthly_saving": 10000, "years": 10,
                              "annual_return": 0.08, "goal_target": 1000000})
        self.assertGreater(result["final_balance"], 1200000)
        self.assertTrue(result["goal"]["reachable"])
        with self.assertRaises(ValidationError):
            svc.what_if({"monthly_saving": True, "years": 10})

    def test_persistence_roundtrip(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "data.json")
            svc = FinanceService(JsonStore(path))
            account = make_account(svc)
            add(svc, account["id"], "Salary credit", 1000)
            reloaded = FinanceService(JsonStore(path))
            self.assertEqual(len(reloaded.list_transactions()), 1)
            self.assertEqual(reloaded.net_worth()["net_worth"], 11000)


if __name__ == "__main__":
    unittest.main()
