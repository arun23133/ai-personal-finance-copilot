"""What-if savings projection maths (pure functions).

Illustrative arithmetic only: a constant assumed return is not a
forecast, and nothing here is financial advice.
"""
from .errors import ValidationError

DISCLAIMER = ("Educational illustration only, not financial advice. "
              "Assumes a constant return and regular monthly saving; "
              "real returns vary and can be negative.")


def _check(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{name} must be a number")
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValidationError(f"{name} must be finite")
    if not lo <= value <= hi:
        raise ValidationError(f"{name} must be between {lo} and {hi}")
    return value


def project_savings(*, monthly_saving, years, annual_return=0.0,
                    starting_balance=0.0, annual_step_up=0.0):
    """Future value of monthly saving with monthly compounding.

    ``annual_step_up`` raises the monthly saving by that fraction each
    year (e.g. 0.10 = save 10% more each year). Returns year-by-year
    balances plus total contributed vs growth, so the assumptions are
    visible rather than hidden inside one number.
    """
    monthly = _check("monthly_saving", monthly_saving, 0, 1e9)
    yrs = _check("years", years, 0.01, 60)
    rate = _check("annual_return", annual_return, -0.5, 1.0)
    balance = _check("starting_balance", starting_balance, -1e12, 1e12)
    step = _check("annual_step_up", annual_step_up, 0, 1.0)
    months = int(round(yrs * 12))
    monthly_rate = (1 + rate) ** (1 / 12) - 1 if rate != 0 else 0.0
    contributed = 0.0
    yearly = []
    current_monthly = monthly
    for month in range(1, months + 1):
        balance = balance * (1 + monthly_rate) + current_monthly
        contributed += current_monthly
        if month % 12 == 0:
            yearly.append({"year": month // 12,
                           "balance": round(balance, 2),
                           "contributed": round(contributed, 2)})
            current_monthly *= (1 + step)
    return {
        "monthly_saving": monthly, "years": yrs,
        "annual_return_assumed": rate,
        "starting_balance": round(float(starting_balance), 2),
        "annual_step_up": step,
        "final_balance": round(balance, 2),
        "total_contributed": round(contributed, 2),
        "growth": round(balance - contributed - float(starting_balance), 2),
        "yearly": yearly,
        "disclaimer": DISCLAIMER,
    }


def months_to_goal(*, target, saved, monthly_saving, annual_return=0.0):
    """Months until ``saved`` + monthly saving reaches ``target``."""
    target = _check("target", target, 0.01, 1e12)
    saved = _check("saved", saved, 0, 1e12)
    monthly = _check("monthly_saving", monthly_saving, 0, 1e9)
    rate = _check("annual_return", annual_return, -0.5, 1.0)
    if saved >= target:
        return {"months": 0, "reachable": True, "disclaimer": DISCLAIMER}
    if monthly <= 0 and rate <= 0:
        return {"months": None, "reachable": False,
                "reason": "no monthly saving and no assumed growth",
                "disclaimer": DISCLAIMER}
    monthly_rate = (1 + rate) ** (1 / 12) - 1 if rate != 0 else 0.0
    balance = saved
    for month in range(1, 12 * 60 + 1):
        balance = balance * (1 + monthly_rate) + monthly
        if balance >= target:
            return {"months": month, "reachable": True,
                    "disclaimer": DISCLAIMER}
    return {"months": None, "reachable": False,
            "reason": "not reached within 60 years at these assumptions",
            "disclaimer": DISCLAIMER}
