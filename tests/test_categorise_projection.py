import math
import unittest

from finance_copilot.categorise import categorise, normalise_description
from finance_copilot.errors import ValidationError
from finance_copilot.projection import months_to_goal, project_savings


class TestCategorise(unittest.TestCase):
    def test_builtin_categories(self):
        cases = [("Salary credit from employer", 95000, "income"),
                 ("Monthly rent payment", -28000, "housing"),
                 ("BigBasket grocery order", -1000, "groceries"),
                 ("Netflix subscription", -649, "subscriptions"),
                 ("Uber ride", -300, "transport"),
                 ("Electricity bill", -1500, "utilities"),
                 ("Mutual fund SIP", -5000, "investment")]
        for description, amount, expected in cases:
            category, reason = categorise(description, amount)
            self.assertEqual(category, expected, description)
            self.assertIn("built-in rule", reason)

    def test_custom_rule_wins_over_builtin(self):
        rules = [{"keyword": "amazon", "category": "education"}]
        category, reason = categorise("Amazon book order", -500, rules)
        self.assertEqual(category, "education")
        self.assertIn("custom rule", reason)

    def test_unknown_expense_uncategorised_not_guessed(self):
        category, _ = categorise("Mystery debit XYZ", -100)
        self.assertEqual(category, "uncategorised")

    def test_unknown_income(self):
        category, _ = categorise("Random credit", 100)
        self.assertEqual(category, "income")

    def test_keyword_boundary_no_false_match(self):
        # "rent" inside "parental" must not trigger housing.
        category, _ = categorise("Parental support gift", -1000)
        self.assertNotEqual(category, "housing")

    def test_normalise_strips_numbers(self):
        self.assertEqual(normalise_description("NETFLIX 123456 ref 789"),
                         "netflix ref")


class TestProjection(unittest.TestCase):
    def test_zero_return_is_just_contributions(self):
        p = project_savings(monthly_saving=10000, years=5, annual_return=0)
        self.assertEqual(p["final_balance"], 600000)
        self.assertEqual(p["growth"], 0)
        self.assertEqual(len(p["yearly"]), 5)

    def test_positive_return_grows(self):
        p = project_savings(monthly_saving=10000, years=10,
                            annual_return=0.10)
        self.assertGreater(p["final_balance"], p["total_contributed"])
        self.assertAlmostEqual(
            p["final_balance"],
            p["total_contributed"] + p["growth"], places=2)

    def test_step_up_increases_contributions(self):
        flat = project_savings(monthly_saving=10000, years=5)
        stepped = project_savings(monthly_saving=10000, years=5,
                                  annual_step_up=0.10)
        self.assertGreater(stepped["total_contributed"],
                           flat["total_contributed"])

    def test_starting_balance_compounds(self):
        p = project_savings(monthly_saving=0, years=1, annual_return=0.12,
                            starting_balance=100000)
        self.assertAlmostEqual(p["final_balance"], 112000, delta=1)

    def test_disclaimer_present(self):
        p = project_savings(monthly_saving=1000, years=1)
        self.assertIn("not financial advice", p["disclaimer"])

    def test_rejects_bad_inputs(self):
        for kwargs in ({"monthly_saving": True, "years": 5},
                       {"monthly_saving": math.nan, "years": 5},
                       {"monthly_saving": 1000, "years": 0},
                       {"monthly_saving": 1000, "years": 100},
                       {"monthly_saving": -5, "years": 5},
                       {"monthly_saving": 1000, "years": 5,
                        "annual_return": math.inf}):
            with self.assertRaises(ValidationError):
                project_savings(**kwargs)

    def test_months_to_goal(self):
        result = months_to_goal(target=120000, saved=0, monthly_saving=10000)
        self.assertEqual(result["months"], 12)
        self.assertTrue(result["reachable"])

    def test_months_to_goal_already_there(self):
        result = months_to_goal(target=1000, saved=2000, monthly_saving=0)
        self.assertEqual(result["months"], 0)

    def test_months_to_goal_unreachable(self):
        result = months_to_goal(target=100000, saved=0, monthly_saving=0)
        self.assertFalse(result["reachable"])
        self.assertIsNone(result["months"])


if __name__ == "__main__":
    unittest.main()
