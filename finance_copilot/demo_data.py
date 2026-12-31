"""Labelled DEMO (fictional) seed data.

A fictional salaried user with three months of transactions, budgets
and goals. Dates are relative to today so budgets/insights always
have current-month data. No real person's finances are represented.
"""
from datetime import date, timedelta


def _shift_month(today, months_ago, day):
    year, month = today.year, today.month - months_ago
    while month <= 0:
        month += 12
        year -= 1
    if months_ago == 0:
        day = min(day, today.day)
    return date(year, month, min(day, 28)).isoformat()


def seed_demo(svc):
    if svc.store.data["meta"].get("demo_seeded"):
        return {"already_seeded": True, "analytics": svc.analytics()}
    today = date.today()

    checking = svc.create_account({
        "name": "Demo Salary Account (fictional)", "type": "checking",
        "currency": "INR", "opening_balance": 42000})
    savings = svc.create_account({
        "name": "Demo Savings (fictional)", "type": "savings",
        "currency": "INR", "opening_balance": 165000})
    svc.create_account({
        "name": "Demo Credit Card (fictional)", "type": "credit_card",
        "currency": "INR", "opening_balance": -11800})
    svc.add_rule({"keyword": "chai point", "category": "dining"})

    # Fixed payments repeat exactly (so recurring detection finds them);
    # everyday spending varies month to month like real life.
    fixed = {"Salary credit - Demo Employer (fictional)",
             "Rent payment to landlord", "Broadband wifi bill",
             "Netflix subscription", "Spotify subscription",
             "Mutual fund SIP investment"}
    factor = {2: 0.92, 1: 1.09, 0: 1.0}
    rows = []
    for months_ago in (2, 1, 0):
        def d(day, m=months_ago):
            return _shift_month(today, m, day)

        rows += [
            (checking, d(1), "Salary credit - Demo Employer (fictional)", 95000),
            (checking, d(3), "Rent payment to landlord", -28000),
            (checking, d(5), "BigBasket grocery order", -4200),
            (checking, d(12), "DMart supermarket groceries", -3600),
            (checking, d(19), "Blinkit grocery delivery", -1450),
            (checking, d(7), "Electricity bill payment", -1850),
            (checking, d(8), "Broadband wifi bill", -999),
            (checking, d(9), "Netflix subscription", -649),
            (checking, d(10), "Spotify subscription", -119),
            (checking, d(6), "Uber ride to office", -420),
            (checking, d(14), "Petrol fuel station", -2500),
            (checking, d(15), "Zomato restaurant order", -890),
            (checking, d(21), "Swiggy biryani order", -640),
            (checking, d(16), "Chai Point with team", -350),
            (checking, d(17), "Amazon shopping order", -2999),
            (checking, d(18), "Pharmacy medical store", -760),
            (checking, d(20), "Mutual fund SIP investment", -15000),
            (savings, d(2), "Interest credit", 640),
        ]
    # One deliberately uncategorised row so the insight/rule flow shows.
    rows.append((checking, _shift_month(today, 0, 22),
                 "Mystery debit reference XYZ", -1234))

    # Apply the monthly variation by re-deriving each row's month offset
    # from its position: rows were appended 18 at a time per month.
    varied = []
    for index, (account, when, description, amount) in enumerate(rows):
        months_ago = 2 - min(index // 18, 2)
        if description not in fixed and amount < 0:
            amount = -round(-amount * factor[months_ago])
        varied.append((account, when, description, amount))
    result = svc.import_transactions([
        {"account_id": account["id"], "date": when,
         "description": description, "amount": amount}
        for account, when, description, amount in varied])

    for category, limit in (("groceries", 12000), ("dining", 6000),
                            ("subscriptions", 1500), ("transport", 5000),
                            ("shopping", 4000)):
        svc.set_budget({"category": category, "monthly_limit": limit})

    svc.create_goal({
        "name": "Emergency fund (demo)", "target_amount": 300000,
        "saved_amount": 165000,
        "deadline": (today + timedelta(days=240)).isoformat()})
    svc.create_goal({
        "name": "Travel fund (demo)", "target_amount": 120000,
        "saved_amount": 35000,
        "deadline": (today + timedelta(days=150)).isoformat()})

    svc.store.data["meta"]["demo_seeded"] = True
    svc.store.save()
    return {"already_seeded": False, "imported": result["imported"],
            "analytics": svc.analytics(), "insights": svc.insights()}
