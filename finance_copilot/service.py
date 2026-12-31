"""Personal finance copilot service.

Accounts, transaction import + explainable categorisation, budgets
with alerts, recurring-payment detection, savings goals, net worth
and deterministic insights. Every insight names the rule and the
numbers behind it. Educational tool only — not financial advice, and
it never connects to a real bank.
"""
import csv
import io
import re
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from .categorise import CATEGORIES, categorise, normalise_description
from .errors import ConflictError, NotFoundError, ValidationError
from .projection import DISCLAIMER, months_to_goal, project_savings
from .store import JsonStore
from .validation import money, opt_date, opt_str, parse_as_of, req_currency, \
    req_date, req_number, req_str, require_dict

ACCOUNT_TYPES = ("checking", "savings", "cash", "investment",
                 "credit_card", "loan")
LIABILITY_TYPES = ("credit_card", "loan")
MAX_AMOUNT = 1e11
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _month_of(iso_date):
    return iso_date[:7]


def _check_month(value):
    if value is None:
        return date.today().strftime("%Y-%m")
    if not isinstance(value, str) or not _MONTH.match(value.strip()):
        raise ValidationError("month must be YYYY-MM")
    return value.strip()


class FinanceService:
    def __init__(self, store=None):
        self.store = store or JsonStore()

    def _next_id(self, kind, prefix):
        seq = int(self.store.data["meta"].get(kind, 0)) + 1
        self.store.data["meta"][kind] = seq
        return f"{prefix}-{seq:04d}"

    def _account(self, account_id):
        account = self.store.data["accounts"].get(account_id)
        if not account:
            raise NotFoundError(f"account {account_id!r} not found")
        return account

    # -- accounts ------------------------------------------------------
    def create_account(self, data):
        require_dict(data)
        name = req_str(data, "name")
        acct_type = opt_str(data, "type", "checking", 32).lower()
        if acct_type not in ACCOUNT_TYPES:
            raise ValidationError(
                f"type must be one of {', '.join(ACCOUNT_TYPES)}")
        opening = req_number(data, "opening_balance", min_value=-MAX_AMOUNT,
                             max_value=MAX_AMOUNT) \
            if data.get("opening_balance") is not None else 0.0
        with self.store.lock:
            for account in self.store.data["accounts"].values():
                if account["name"].lower() == name.lower():
                    raise ConflictError(f"account {name!r} already exists")
            account = {"id": self._next_id("account_seq", "ACC"),
                       "name": name, "type": acct_type,
                       "currency": req_currency(data),
                       "opening_balance": money(opening),
                       "created_at": _now()}
            self.store.data["accounts"][account["id"]] = account
            self.store.save()
            return self._account_view(account)

    def _balance(self, account_id):
        account = self.store.data["accounts"][account_id]
        return money(account["opening_balance"] + sum(
            t["amount"] for t in self.store.data["transactions"]
            if t["account_id"] == account_id))

    def _account_view(self, account):
        view = dict(account)
        view["balance"] = self._balance(account["id"])
        view["is_liability"] = account["type"] in LIABILITY_TYPES
        view["transaction_count"] = sum(
            1 for t in self.store.data["transactions"]
            if t["account_id"] == account["id"])
        return view

    def list_accounts(self):
        with self.store.lock:
            return [self._account_view(a)
                    for a in self.store.data["accounts"].values()]

    def net_worth(self):
        with self.store.lock:
            views = self.list_accounts()
            assets = money(sum(v["balance"] for v in views
                               if not v["is_liability"]))
            liabilities = money(sum(v["balance"] for v in views
                                    if v["is_liability"]))
            return {"assets": assets, "liabilities": liabilities,
                    "net_worth": money(assets + liabilities),
                    "accounts": views,
                    "note": "Liability accounts carry a negative balance "
                            "(amount owed); net worth = assets + liabilities.",
                    "disclaimer": DISCLAIMER}

    # -- transactions --------------------------------------------------
    def _validate_txn(self, data):
        require_dict(data, "transaction")
        account_id = req_str(data, "account_id", 64)
        self._account(account_id)
        amount = req_number(data, "amount", min_value=-MAX_AMOUNT,
                            max_value=MAX_AMOUNT)
        if amount == 0:
            raise ValidationError("amount must be non-zero "
                                  "(negative = money out, positive = money in)")
        txn_date = req_date(data, "date")
        description = req_str(data, "description", 300)
        category = opt_str(data, "category", "", 64).lower()
        if category:
            reason = "category supplied explicitly"
        else:
            category, reason = categorise(
                description, amount, self.store.data["rules"])
        return {"account_id": account_id, "date": txn_date.isoformat(),
                "description": description, "amount": money(amount),
                "category": category, "category_reason": reason}

    @staticmethod
    def _fingerprint(txn):
        return "|".join([txn["account_id"], txn["date"],
                         f"{txn['amount']:.2f}",
                         normalise_description(txn["description"])])

    def add_transaction(self, data):
        with self.store.lock:
            txn = self._validate_txn(data)
            txn.update({"id": self._next_id("txn_seq", "TXN"),
                        "source": "manual", "created_at": _now()})
            self.store.data["transactions"].append(txn)
            self.store.save()
            return dict(txn)

    def import_transactions(self, items):
        """Import a list of transaction dicts; duplicates (same account,
        date, amount and normalised description) are skipped, bad rows
        are reported rather than aborting the whole import."""
        if not isinstance(items, list):
            raise ValidationError("transactions must be a JSON array")
        if len(items) > 5000:
            raise ValidationError("import at most 5000 transactions at a time")
        with self.store.lock:
            seen = {self._fingerprint(t)
                    for t in self.store.data["transactions"]}
            imported, skipped, errors = [], 0, []
            for index, item in enumerate(items):
                try:
                    txn = self._validate_txn(item)
                except Exception as exc:  # per-row report, keep importing
                    errors.append({"row": index, "error": str(exc)})
                    continue
                fingerprint = self._fingerprint(txn)
                if fingerprint in seen:
                    skipped += 1
                    continue
                seen.add(fingerprint)
                txn.update({"id": self._next_id("txn_seq", "TXN"),
                            "source": "import", "created_at": _now()})
                self.store.data["transactions"].append(txn)
                imported.append(txn)
            self.store.save()
            return {"imported": len(imported), "skipped_duplicates": skipped,
                    "errors": errors, "transactions": imported}

    def import_csv(self, text, default_account_id=None):
        """Import CSV with header: date,description,amount[,account_id,category]."""
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("csv text must be a non-empty string")
        if len(text) > 1_000_000:
            raise ValidationError("csv text too large (1 MB cap)")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or not {"date", "description", "amount"} \
                <= {f.strip().lower() for f in reader.fieldnames if f}:
            raise ValidationError(
                "csv header must include date,description,amount")
        items = []
        for row in reader:
            clean = {(k or "").strip().lower(): (v or "").strip()
                     for k, v in row.items()}
            try:
                amount = float(clean.get("amount", ""))
            except ValueError:
                amount = clean.get("amount")  # let validation report it
            items.append({
                "account_id": clean.get("account_id") or default_account_id,
                "date": clean.get("date"), "description": clean.get("description"),
                "amount": amount, "category": clean.get("category") or None})
        return self.import_transactions(items)

    def list_transactions(self, account_id=None, category=None, month=None,
                          limit=200):
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or not 1 <= limit <= 5000:
            raise ValidationError("limit must be an integer between 1 and 5000")
        month = _check_month(month) if month else None
        with self.store.lock:
            txns = [dict(t) for t in self.store.data["transactions"]
                    if (account_id is None or t["account_id"] == account_id)
                    and (category is None or t["category"] == category)
                    and (month is None or _month_of(t["date"]) == month)]
            return sorted(txns, key=lambda t: (t["date"], t["id"]),
                          reverse=True)[:limit]

    # -- categorisation rules ------------------------------------------
    def add_rule(self, data):
        require_dict(data)
        keyword = req_str(data, "keyword", 100).lower()
        category = req_str(data, "category", 64).lower()
        with self.store.lock:
            if any(r["keyword"] == keyword for r in self.store.data["rules"]):
                raise ConflictError(f"a rule for {keyword!r} already exists")
            rule = {"keyword": keyword, "category": category,
                    "created_at": _now()}
            self.store.data["rules"].append(rule)
            self.store.save()
            return dict(rule)

    def list_rules(self):
        with self.store.lock:
            return {"custom": [dict(r) for r in self.store.data["rules"]],
                    "builtin_categories": CATEGORIES}

    def recategorise(self, only_uncategorised=True):
        with self.store.lock:
            changed = 0
            for txn in self.store.data["transactions"]:
                if only_uncategorised and txn["category"] != "uncategorised":
                    continue
                category, reason = categorise(
                    txn["description"], txn["amount"],
                    self.store.data["rules"])
                if category != txn["category"]:
                    txn["category"], txn["category_reason"] = category, reason
                    changed += 1
            self.store.save()
            return {"changed": changed}

    # -- budgets ---------------------------------------------------------
    def set_budget(self, data):
        require_dict(data)
        category = req_str(data, "category", 64).lower()
        limit = req_number(data, "monthly_limit", min_value=0,
                           max_value=MAX_AMOUNT, exclusive_min=True)
        with self.store.lock:
            budget = {"category": category, "monthly_limit": money(limit),
                      "updated_at": _now()}
            self.store.data["budgets"][category] = budget
            self.store.save()
            return dict(budget)

    def delete_budget(self, category):
        with self.store.lock:
            if category not in self.store.data["budgets"]:
                raise NotFoundError(f"no budget for {category!r}")
            del self.store.data["budgets"][category]
            self.store.save()
            return {"deleted": category}

    def budget_status(self, month=None):
        month = _check_month(month)
        with self.store.lock:
            spent = defaultdict(float)
            for txn in self.store.data["transactions"]:
                if _month_of(txn["date"]) == month and txn["amount"] < 0:
                    spent[txn["category"]] += -txn["amount"]
            rows = []
            for category, budget in sorted(self.store.data["budgets"].items()):
                used = money(spent.get(category, 0.0))
                limit = budget["monthly_limit"]
                pct = round(100 * used / limit, 2) if limit else 0.0
                status = "over" if pct >= 100 else \
                    "warning" if pct >= 80 else "ok"
                rows.append({"category": category, "monthly_limit": limit,
                             "spent": used, "remaining": money(limit - used),
                             "pct_used": pct, "status": status,
                             "alert": status != "ok"})
            return {"month": month, "budgets": rows,
                    "alerts": [r for r in rows if r["alert"]]}

    # -- goals -----------------------------------------------------------
    def create_goal(self, data):
        require_dict(data)
        name = req_str(data, "name")
        target = req_number(data, "target_amount", min_value=0,
                            max_value=MAX_AMOUNT, exclusive_min=True)
        saved = req_number(data, "saved_amount", min_value=0,
                           max_value=MAX_AMOUNT) \
            if data.get("saved_amount") is not None else 0.0
        deadline = opt_date(data, "deadline")
        with self.store.lock:
            goal = {"id": self._next_id("goal_seq", "GOAL"), "name": name,
                    "target_amount": money(target),
                    "saved_amount": money(saved),
                    "deadline": deadline.isoformat() if deadline else None,
                    "created_at": _now()}
            self.store.data["goals"][goal["id"]] = goal
            self.store.save()
            return self._goal_view(goal)

    def _goal_view(self, goal, as_of=None):
        as_of = as_of or date.today()
        view = dict(goal)
        view["progress_pct"] = round(
            100 * goal["saved_amount"] / goal["target_amount"], 2) \
            if goal["target_amount"] else 0.0
        view["remaining"] = money(max(
            0.0, goal["target_amount"] - goal["saved_amount"]))
        view["achieved"] = goal["saved_amount"] >= goal["target_amount"]
        if goal["deadline"] and not view["achieved"]:
            days = (date.fromisoformat(goal["deadline"]) - as_of).days
            view["days_to_deadline"] = days
            view["required_monthly"] = money(
                view["remaining"] / max(days / 30.44, 0.01)) if days > 0 \
                else view["remaining"]
        else:
            view["days_to_deadline"] = None
            view["required_monthly"] = None
        return view

    def list_goals(self, as_of=None):
        as_of_date = parse_as_of(as_of) if as_of else None
        with self.store.lock:
            return [self._goal_view(g, as_of_date)
                    for g in self.store.data["goals"].values()]

    def contribute_goal(self, goal_id, data):
        require_dict(data)
        amount = req_number(data, "amount", min_value=0, max_value=MAX_AMOUNT,
                            exclusive_min=True)
        with self.store.lock:
            goal = self.store.data["goals"].get(goal_id)
            if not goal:
                raise NotFoundError(f"goal {goal_id!r} not found")
            goal["saved_amount"] = money(goal["saved_amount"] + amount)
            self.store.save()
            return self._goal_view(goal)

    # -- recurring detection ---------------------------------------------
    def recurring(self):
        with self.store.lock:
            groups = defaultdict(list)
            for txn in self.store.data["transactions"]:
                key = (normalise_description(txn["description"]),
                       txn["amount"] < 0)
                if key[0]:
                    groups[key].append(txn)
            results = []
            for (name, is_expense), txns in groups.items():
                if len(txns) < 3:
                    continue
                txns = sorted(txns, key=lambda t: t["date"])
                amounts = [abs(t["amount"]) for t in txns]
                median_amount = statistics.median(amounts)
                if median_amount == 0 or max(amounts) > median_amount * 1.05 \
                        or min(amounts) < median_amount * 0.95:
                    continue  # amounts too variable to call it recurring
                dates = [date.fromisoformat(t["date"]) for t in txns]
                intervals = [(b - a).days for a, b in zip(dates, dates[1:])]
                median_interval = statistics.median(intervals)
                cadence = ("weekly" if 6 <= median_interval <= 8 else
                           "monthly" if 25 <= median_interval <= 35 else
                           "quarterly" if 80 <= median_interval <= 100 else
                           "yearly" if 350 <= median_interval <= 380 else None)
                if cadence is None:
                    continue
                monthly_equiv = median_amount * 30.44 / median_interval
                results.append({
                    "description": txns[-1]["description"],
                    "normalised": name,
                    "kind": "expense" if is_expense else "income",
                    "category": txns[-1]["category"],
                    "cadence": cadence,
                    "occurrences": len(txns),
                    "typical_amount": money(median_amount),
                    "monthly_equivalent": money(monthly_equiv),
                    "last_date": txns[-1]["date"],
                    "next_expected": (dates[-1] + timedelta(
                        days=round(median_interval))).isoformat(),
                })
            return sorted(results, key=lambda r: -r["monthly_equivalent"])

    # -- analytics & insights --------------------------------------------
    def analytics(self, month=None):
        month = _check_month(month) if month else None
        with self.store.lock:
            txns = [t for t in self.store.data["transactions"]
                    if month is None or _month_of(t["date"]) == month]
            income = money(sum(t["amount"] for t in txns
                               if t["amount"] > 0
                               and t["category"] != "transfer"))
            # Investment outflows (e.g. a SIP) are saving, not spending,
            # so they are tracked separately from expenses.
            expenses = money(sum(-t["amount"] for t in txns
                                 if t["amount"] < 0
                                 and t["category"] not in ("transfer", "investment")))
            invested = money(sum(-t["amount"] for t in txns
                                 if t["amount"] < 0
                                 and t["category"] == "investment"))
            by_category = defaultdict(float)
            for txn in txns:
                if txn["amount"] < 0 and txn["category"] not in ("transfer", "investment"):
                    by_category[txn["category"]] += -txn["amount"]
            by_month = {}
            for txn in self.store.data["transactions"]:
                row = by_month.setdefault(_month_of(txn["date"]),
                                          {"income": 0.0, "expenses": 0.0})
                if txn["category"] in ("transfer", "investment"):
                    continue
                if txn["amount"] > 0:
                    row["income"] += txn["amount"]
                else:
                    row["expenses"] += -txn["amount"]
            for row in by_month.values():
                row["income"] = money(row["income"])
                row["expenses"] = money(row["expenses"])
                row["savings"] = money(row["income"] - row["expenses"])
            merchants = defaultdict(float)
            for txn in txns:
                if txn["amount"] < 0:
                    merchants[normalise_description(
                        txn["description"])] += -txn["amount"]
            expense_txns = [t for t in txns if t["amount"] < 0]
            return {
                "month": month or "all",
                "transactions": len(txns),
                "income": income, "expenses": expenses, "invested": invested,
                "savings": money(income - expenses),
                "savings_rate_pct": round(100 * (income - expenses) / income, 2)
                if income else None,
                "spending_by_category": [
                    {"category": k, "amount": money(v),
                     "share_pct": round(100 * v / expenses, 2) if expenses else 0}
                    for k, v in sorted(by_category.items(),
                                       key=lambda kv: -kv[1])],
                "by_month": [{"month": k, **v}
                             for k, v in sorted(by_month.items())],
                "top_merchants": [
                    {"merchant": k, "amount": money(v)}
                    for k, v in sorted(merchants.items(),
                                       key=lambda kv: -kv[1])[:5] if k],
                "largest_expense": dict(min(expense_txns,
                                            key=lambda t: t["amount"]))
                if expense_txns else None,
                "uncategorised_count": sum(
                    1 for t in txns if t["category"] == "uncategorised"),
                "net_worth": self.net_worth()["net_worth"],
                "disclaimer": DISCLAIMER,
            }

    def insights(self, as_of=None):
        as_of_date = parse_as_of(as_of)
        month = as_of_date.strftime("%Y-%m")
        with self.store.lock:
            found = []

            def add(rule, severity, message, evidence):
                found.append({"rule": rule, "severity": severity,
                              "message": message, "evidence": evidence})

            for row in self.budget_status(month)["budgets"]:
                if row["status"] == "over":
                    add("budget_over", "alert",
                        f"{row['category']} budget exceeded: spent "
                        f"{row['spent']:,.0f} of {row['monthly_limit']:,.0f} "
                        f"({row['pct_used']}%) in {month}.", row)
                elif row["status"] == "warning":
                    add("budget_warning", "warning",
                        f"{row['category']} budget at {row['pct_used']}% "
                        f"({row['spent']:,.0f} of {row['monthly_limit']:,.0f}).",
                        row)

            current = self.analytics(month)
            if current["savings_rate_pct"] is not None:
                rate = current["savings_rate_pct"]
                if rate < 0:
                    add("spending_more_than_income", "alert",
                        f"Spending exceeds income this month "
                        f"(savings rate {rate}%).",
                        {"income": current["income"],
                         "expenses": current["expenses"]})
                elif rate < 10:
                    add("low_savings_rate", "warning",
                        f"Savings rate is {rate}% this month, below the "
                        "commonly cited 10-20% educational rule of thumb.",
                        {"income": current["income"],
                         "expenses": current["expenses"]})
                elif rate >= 20:
                    add("healthy_savings_rate", "positive",
                        f"Savings rate is {rate}% this month.",
                        {"income": current["income"],
                         "expenses": current["expenses"]})

            months = current["by_month"]
            if len(months) >= 2:
                prev, last = months[-2], months[-1]
                if prev["expenses"] > 0:
                    change = 100 * (last["expenses"] - prev["expenses"]) \
                        / prev["expenses"]
                    if change >= 30:
                        add("spending_jump", "warning",
                            f"Expenses rose {change:.0f}% vs last month "
                            f"({prev['expenses']:,.0f} -> "
                            f"{last['expenses']:,.0f}).",
                            {"previous": prev, "current": last})

            recurring = self.recurring()
            subs = [r for r in recurring if r["kind"] == "expense"]
            if subs:
                total = money(sum(r["monthly_equivalent"] for r in subs))
                add("recurring_payments", "info",
                    f"{len(subs)} recurring payment(s) detected, about "
                    f"{total:,.0f}/month in total.",
                    {"monthly_total": total,
                     "items": [r["description"] for r in subs]})
                soon = [r for r in subs
                        if 0 <= (date.fromisoformat(r["next_expected"])
                                 - as_of_date).days <= 7]
                for r in soon:
                    add("recurring_due_soon", "info",
                        f"{r['description']} (~{r['typical_amount']:,.0f}) "
                        f"expected around {r['next_expected']}.", r)

            monthly_expenses = [m["expenses"] for m in months if m["expenses"]]
            savings_balance = money(sum(
                v["balance"] for v in self.list_accounts()
                if v["type"] in ("savings", "cash")))
            if monthly_expenses:
                avg = sum(monthly_expenses) / len(monthly_expenses)
                cover = savings_balance / avg if avg else 0
                severity = "positive" if cover >= 6 else \
                    "warning" if cover < 3 else "info"
                add("emergency_fund_cover", severity,
                    f"Savings/cash cover about {cover:.1f} month(s) of "
                    f"average spending ({avg:,.0f}/month). Educational "
                    "rule of thumb is often 3-6 months.",
                    {"savings_balance": savings_balance,
                     "avg_monthly_expenses": money(avg),
                     "months_of_cover": round(cover, 2)})

            if current["uncategorised_count"]:
                add("uncategorised_transactions", "info",
                    f"{current['uncategorised_count']} transaction(s) this "
                    "month are uncategorised; add a custom rule to teach "
                    "the copilot.", {"count": current["uncategorised_count"]})

            for goal in self.list_goals(as_of_date):
                if not goal["achieved"] and goal["days_to_deadline"] is not None \
                        and 0 <= goal["days_to_deadline"] <= 90 \
                        and goal["progress_pct"] < 50:
                    add("goal_at_risk", "warning",
                        f"Goal {goal['name']!r} is {goal['progress_pct']}% "
                        f"funded with {goal['days_to_deadline']} days left; "
                        f"about {goal['required_monthly']:,.0f}/month needed.",
                        goal)

            worth = self.net_worth()
            if worth["net_worth"] < 0:
                add("negative_net_worth", "alert",
                    f"Net worth is negative ({worth['net_worth']:,.0f}): "
                    "liabilities exceed assets in the accounts tracked.",
                    {"assets": worth["assets"],
                     "liabilities": worth["liabilities"]})

            return {"as_of": as_of_date.isoformat(), "insights": found,
                    "disclaimer": DISCLAIMER}

    # -- what-if ---------------------------------------------------------
    def what_if(self, data):
        require_dict(data)
        result = project_savings(
            monthly_saving=req_number(data, "monthly_saving", min_value=0,
                                      max_value=1e9),
            years=req_number(data, "years", min_value=0, max_value=60,
                             exclusive_min=True),
            annual_return=req_number(data, "annual_return", min_value=-0.5,
                                     max_value=1.0)
            if data.get("annual_return") is not None else 0.0,
            starting_balance=req_number(data, "starting_balance",
                                        min_value=-MAX_AMOUNT,
                                        max_value=MAX_AMOUNT)
            if data.get("starting_balance") is not None else 0.0,
            annual_step_up=req_number(data, "annual_step_up", min_value=0,
                                      max_value=1.0)
            if data.get("annual_step_up") is not None else 0.0)
        if data.get("goal_target") is not None:
            result["goal"] = months_to_goal(
                target=req_number(data, "goal_target", min_value=0,
                                  max_value=MAX_AMOUNT, exclusive_min=True),
                saved=result["starting_balance"]
                if result["starting_balance"] > 0 else 0.0,
                monthly_saving=result["monthly_saving"],
                annual_return=result["annual_return_assumed"])
        return result
