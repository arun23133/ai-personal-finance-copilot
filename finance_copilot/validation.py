"""Strict input validation shared by the service layer.

Every number coming from JSON/CLI input is checked for bool, NaN and
infinity: ``True`` is an ``int`` in Python and ``json.loads`` happily
parses ``NaN``/``Infinity``, so both must be rejected explicitly.
"""
import math
import re
from datetime import date

from .errors import ValidationError

_CURRENCY = re.compile(r"^[A-Z]{3}$")


def require_dict(value, what="request body"):
    if not isinstance(value, dict):
        raise ValidationError(f"{what} must be a JSON object")
    return value


def req_str(data, field, max_len=200):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    value = value.strip()
    if len(value) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return value


def opt_str(data, field, default="", max_len=500):
    value = data.get(field, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    value = value.strip()
    if len(value) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return value


def req_number(data, field, *, min_value=None, max_value=None,
               exclusive_min=False):
    value = data.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise ValidationError(f"{field} must be finite (NaN/infinity rejected)")
    if min_value is not None:
        if exclusive_min and value <= min_value:
            raise ValidationError(f"{field} must be greater than {min_value}")
        if not exclusive_min and value < min_value:
            raise ValidationError(f"{field} must be at least {min_value}")
    if max_value is not None and value > max_value:
        raise ValidationError(f"{field} must be at most {max_value}")
    return value


def opt_number(data, field, default, **kw):
    if data.get(field) is None:
        return default
    return req_number(data, field, **kw)


def req_date(data, field):
    value = data.get(field)
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be an ISO date string (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ValidationError(f"{field} must be an ISO date string (YYYY-MM-DD)")


def opt_date(data, field, default=None):
    if data.get(field) is None:
        return default
    return req_date(data, field)


def req_currency(data, field="currency", default="INR"):
    value = data.get(field, default)
    if not isinstance(value, str) or not _CURRENCY.match(value.strip().upper()):
        raise ValidationError(f"{field} must be a 3-letter currency code")
    return value.strip().upper()


def parse_as_of(value):
    """Accept None, a date, or an ISO date string; return a date."""
    if value is None:
        return date.today()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            raise ValidationError("as_of must be an ISO date string (YYYY-MM-DD)")
    raise ValidationError("as_of must be an ISO date string (YYYY-MM-DD)")


def money(value):
    return round(float(value) + 0.0, 2)
