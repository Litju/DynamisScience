"""Shared input checks, typed refusals and the finite-result boundary of every kernel."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from functools import wraps
from math import frexp, isfinite, ldexp, ulp
from numbers import Real
from sys import float_info

MAX_VALUES = 200_000
CODES = {
    "MALFORMED_REQUEST": "The request or method reference does not have the registered shape.",
    "UNSUPPORTED_SCHEMA": "The schema version is not supported by this package.",
    "UNKNOWN_METHOD": "No provider is registered for this method.",
    "INCOMPATIBLE_VERSION": "The method exists, but not with this version and policy.",
    "UNIT_MISMATCH": "The declared units do not satisfy the method's unit policy.",
    "IN_PROCESS_ONLY": "The method needs a local callable and has no serialized form.",
    "RUNTIME_UNAVAILABLE": "The pinned optional inference runtime is absent or different.",
    "INVALID_INPUT": "An argument has the wrong type, shape, identity or range.",
    "LIMIT_EXCEEDED": "The input exceeds a declared resource bound.",
    "PAIRING_MISMATCH": "Pairs, seeds, people or scopes do not match.",
    "INSUFFICIENT_DATA": "There are fewer eligible independent units than the method needs.",
    "DEGENERATE_DATA": "Spread, association or covariance does not identify the estimand.",
    "INTERVAL_UNDEFINED": "The point estimate may exist, but its interval does not.",
    "NUMERIC_RANGE": "A result cannot be represented as a finite, resolved binary64 number.",
}


class Refusal(ValueError):
    """A deliberate refusal. Existing ``except ValueError`` handlers keep working."""

    def __init__(self, code: str, message: str):
        assert code in CODES
        super().__init__(message)
        self.code = code


def integer(value):
    """Exact portable integer domain shared with Number.isSafeInteger."""
    if type(value) in (int, float) and abs(value) <= 2**53 - 1 and int(value) == value:
        return int(value)
    raise Refusal("INVALID_INPUT", "Expected a safe integer.")


def identifier(value):
    if isinstance(value, str) and value.strip():
        return value
    return integer(value)


def real(value, label="Measurement") -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise Refusal("INVALID_INPUT", f"{label} must be a real number.")
    try:
        value = float(value)
    except OverflowError as error:
        raise Refusal("NUMERIC_RANGE", f"{label} exceeds the supported numeric range.") from error
    if not isfinite(value):
        raise Refusal("INVALID_INPUT", f"{label} must be finite.")
    return value


def probability(value, label="Confidence") -> float:
    value = real(value, label)
    if not 0 < value < 1:
        raise Refusal("INVALID_INPUT", f"{label} must be strictly between zero and one.")
    return value


def flag(value, label) -> bool:
    if type(value).__name__ not in ("bool", "bool_"):  # The second is NumPy's.
        raise Refusal("INVALID_INPUT", f"{label} must be true or false.")
    return bool(value)


def ordered(values, label="Measurements"):
    """Refuse containers that iterate over characters, keys or an arbitrary order."""
    if isinstance(values, (str, bytes, dict, set, frozenset)):
        raise Refusal("INVALID_INPUT", f"{label} must be an ordered list.")
    return values


def numbers(values, *, limit=MAX_VALUES) -> tuple[float, ...]:
    result = []
    for value in ordered(values):
        if len(result) >= limit:
            raise Refusal("LIMIT_EXCEEDED", f"This calculation accepts at most {limit:,} values.")
        result.append(real(value))
    return tuple(result)


def exponent(values) -> int:
    """Power of two for overflow-safe squares. Zero at ordinary scales, which keeps their bits unchanged."""
    power = frexp(max(map(abs, values)))[1]
    return 0 if -100 <= power <= 100 else power


def scaled(values, power: int) -> list[float]:
    return [ldexp(v, -power) for v in values] if power else list(values)


def restore(value: float, power: int) -> float:
    """Undo ``scaled``. Refuse a nonzero value that would vanish or lose precision."""
    result = ldexp(value, power)
    if value and abs(result) < float_info.min:
        raise Refusal("NUMERIC_RANGE", "The result is too small to represent accurately.")
    return result


def resolution(values) -> float:
    """Differences at or below this size are indistinguishable from binary64 rounding."""
    return 8 * ulp(max(map(abs, values)))


def squarable(values) -> None:
    """Refuse spreads whose squared-unit results would silently underflow."""
    if 0 < max(values) - min(values) < 1e-150:
        raise Refusal("NUMERIC_RANGE", "The spread is too small to report squared-unit results.")


def _finite(value) -> bool:
    if isinstance(value, float):
        return isfinite(value)
    if isinstance(value, dict):
        return all(map(_finite, value.values()))
    if isinstance(value, (list, tuple)):
        return all(map(_finite, value))
    if is_dataclass(value):
        return all(_finite(getattr(value, f.name)) for f in fields(value))
    return True


def kernel(fn):
    """Return finite results or a typed refusal. Mistakes in the call signature stay TypeError."""
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            result = fn(*args, **kwargs)
        except Refusal:
            raise
        except (OverflowError, ZeroDivisionError, FloatingPointError) as error:
            raise Refusal("NUMERIC_RANGE", "These values do not support a finite, numerically stable result.") from error
        except (TypeError, AttributeError) as error:
            if error.__traceback__.tb_next is None:
                raise
            raise Refusal("INVALID_INPUT", f"An argument has an unsupported type: {error}") from error
        except ValueError as error:
            raise Refusal("INVALID_INPUT", str(error)) from error
        if not _finite(result):
            raise Refusal("NUMERIC_RANGE", "These values do not support a finite, numerically stable result.")
        return result
    return checked
