"""Dynamis evidence v2. Canonical JSON for parsed binary64 data (RFC 8785)."""
from decimal import Decimal
from hashlib import sha256
import json
import math

PROFILE = "dynamis-stats/jcs-2"


def _number(x):
    if isinstance(x, int) and abs(x) > 2**53 - 1 and float(x) != x:
        raise ValueError("Integer loses precision in binary64")
    x = float(x)
    if not math.isfinite(x):
        raise ValueError("Nonfinite number")
    if not x:
        return "0"
    # CPython and ECMAScript both select shortest round-trip significands.
    digits = repr(x)
    if 1e-6 <= abs(x) < 1e21:
        return format(Decimal(digits), "f").removesuffix(".0")
    mantissa, exponent = digits.split("e")
    return f"{mantissa}e{int(exponent):+d}"


def canonical(value):
    if value is None or isinstance(value, (str, bool)):
        return json.dumps(value, ensure_ascii=False).encode().decode()
    if isinstance(value, (float, int)):
        return _number(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(map(canonical, value)) + "]"
    if isinstance(value, dict):
        if "__proto__" in value or any(not isinstance(k, str) for k in value):
            raise ValueError("Invalid member")
        keys = sorted(value, key=lambda k: k.encode("utf-16-be"))
        return "{" + ",".join(canonical(k) + ":" + canonical(value[k]) for k in keys) + "}"
    raise TypeError("Expected JSON data")


def parse(document):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate member")
        return obj
    value = json.loads(document, object_pairs_hook=unique)
    canonical(value)
    return value


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()
