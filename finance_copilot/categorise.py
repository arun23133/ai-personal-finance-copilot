"""Deterministic, explainable transaction categorisation.

Keyword rules (custom rules first, then built-ins) — no ML model and
no black box: every categorised transaction records which rule matched
and why, so a wrong category can always be traced and fixed with a
custom rule. Sign also matters: money in is income unless a rule says
otherwise; money out with no match is "uncategorised", never guessed.
"""
import re

# (category, keywords) — matched as whole-ish substrings, case-insensitive.
BUILTIN_RULES = [
    ("income", ["salary", "payroll", "stipend", "bonus payout",
                "interest credit", "dividend"]),
    ("housing", ["rent", "landlord", "maintenance charges", "home loan emi",
                 "mortgage"]),
    ("groceries", ["grocery", "groceries", "supermarket", "bigbasket",
                   "blinkit", "zepto", "dmart", "kirana"]),
    ("dining", ["restaurant", "cafe", "coffee", "zomato", "swiggy",
                "pizza", "burger", "biryani"]),
    ("transport", ["uber", "ola", "petrol", "diesel", "fuel", "metro card",
                   "fastag", "parking", "irctc", "flight ticket"]),
    ("utilities", ["electricity", "water bill", "broadband", "wifi",
                   "mobile recharge", "gas bill", "dth"]),
    ("subscriptions", ["netflix", "spotify", "prime video", "hotstar",
                       "youtube premium", "icloud", "subscription"]),
    ("health", ["pharmacy", "hospital", "clinic", "doctor", "medical",
                "gym", "fitness"]),
    ("shopping", ["amazon", "flipkart", "myntra", "mall", "clothing",
                  "electronics store"]),
    ("education", ["course", "tuition", "udemy", "coursera", "books",
                   "school fees"]),
    ("transfer", ["transfer to", "transfer from", "upi transfer",
                  "self transfer"]),
    ("fees", ["bank charges", "late fee", "annual fee", "processing fee"]),
    ("investment", ["mutual fund", "sip", "zerodha", "groww", "ppf",
                    "fixed deposit"]),
]

CATEGORIES = [c for c, _ in BUILTIN_RULES] + ["uncategorised", "other"]


def _matches(keyword, text):
    return re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])",
                     text) is not None


def categorise(description, amount, custom_rules=()):
    """Return (category, explanation). Custom rules are dicts with
    ``keyword`` and ``category`` and win over built-ins."""
    text = (description or "").lower()
    for rule in custom_rules:
        keyword = str(rule.get("keyword", "")).lower().strip()
        if keyword and _matches(keyword, text):
            return rule["category"], f"custom rule: {keyword!r} -> {rule['category']}"
    for category, keywords in BUILTIN_RULES:
        for keyword in keywords:
            if _matches(keyword, text):
                return category, f"built-in rule: {keyword!r} -> {category}"
    if amount > 0:
        return "income", "no rule matched; positive amount treated as income"
    return "uncategorised", "no rule matched; left uncategorised (not guessed)"


def normalise_description(description):
    """Collapse a description for recurring-payment grouping: lowercase,
    strip digits/reference numbers and punctuation."""
    text = re.sub(r"[0-9]+", " ", (description or "").lower())
    text = re.sub(r"[^a-z ]+", " ", text)
    return " ".join(text.split())
