"""Bounded JSON for the integer-only security contracts in this reference pack.

Not an HTTP server. Proxy streaming/decompression/header/time budgets are separate.
Do not use this parser before a provider's raw-body signature verification.
"""
from dataclasses import dataclass
import json
import re


class Rejected(ValueError):
    """Stable code only: never include the rejected body or secrets in the error."""


@dataclass(frozen=True)
class Limits:
    body_bytes: int = 65536
    depth: int = 16
    nodes: int = 2048
    string_bytes: int = 4096
    object_keys: int = 64
    array_items: int = 100
    safe_integer: int = 9007199254740991

    def __post_init__(self):
        # Configuration is trusted but can still be malformed. No unlimited mode.
        ceilings = {"body_bytes":10485760, "depth":32, "nodes":100000,
                    "string_bytes":1048576, "object_keys":1000,
                    "array_items":1000, "safe_integer":9007199254740991}
        for field, ceiling in ceilings.items():
            value = getattr(self, field)
            if type(value) is not int or not 1 <= value <= ceiling:
                raise Rejected("LIMIT_CONFIGURATION_INVALID")


DEFAULT = Limits()


def require_integer(value, low=0, high=DEFAULT.safe_integer):
    # bool is an int subclass in Python. It must never be money, sequence or time.
    if type(value) is not int or not low <= value <= high:
        raise Rejected("INTEGER_RANGE_OR_TYPE")
    return value


def identifier(value):
    if type(value) is not str or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value) is None:
        raise Rejected("IDENTIFIER_FORMAT")
    return value


def exact_fields(obj, required, optional=frozenset()):
    if type(obj) is not dict or set(obj) - (set(required) | set(optional)) or set(required) - set(obj):
        raise Rejected("OBJECT_FIELDS")


def _depth_before_parse(text, limit):
    depth, quoted, escaped = 0, False, False
    for ch in text:
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "[{":
            depth += 1
            if depth > limit:
                raise Rejected("JSON_DEPTH")
        elif ch in "]}":
            depth -= 1
            if depth < 0:
                raise Rejected("JSON_SYNTAX")


def bounded_json(raw, limits=DEFAULT):
    if type(raw) is not bytes:
        raise Rejected("BODY_BYTES_REQUIRED")
    if len(raw) > limits.body_bytes:
        raise Rejected("BODY_TOO_LARGE")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeError:
        raise Rejected("UTF8_REQUIRED") from None
    _depth_before_parse(text, limits.depth)

    def pairs(items):
        if len(items) > limits.object_keys:
            raise Rejected("OBJECT_KEYS_LIMIT")
        out = {}
        for key, value in items:
            if key in out:
                raise Rejected("DUPLICATE_KEY")
            out[key] = value
        return out

    def integer(token):
        # A lexical bound prevents pathological big-integer conversion first.
        if len(token.lstrip("-")) > 16:
            raise Rejected("INTEGER_RANGE_OR_TYPE")
        return require_integer(int(token), -limits.safe_integer, limits.safe_integer)

    def non_integer(_):
        raise Rejected("NON_INTEGER_NUMBER")

    try:
        obj = json.loads(text, object_pairs_hook=pairs, parse_int=integer,
                         parse_float=non_integer, parse_constant=non_integer)
    except Rejected:
        raise
    except (ValueError, RecursionError, OverflowError):
        raise Rejected("JSON_SYNTAX") from None
    pending, count = [obj], 0
    while pending:
        value = pending.pop()
        count += 1
        if count > limits.nodes:
            raise Rejected("NODE_LIMIT")
        if type(value) is str:
            try:
                size = len(value.encode("utf-8", errors="strict"))
            except UnicodeError:
                raise Rejected("INVALID_UNICODE") from None
            if size > limits.string_bytes:
                raise Rejected("STRING_LIMIT")
            if "\x00" in value:
                raise Rejected("NUL_NOT_ALLOWED")
        elif type(value) is list:
            if len(value) > limits.array_items:
                raise Rejected("ARRAY_LIMIT")
            pending.extend(value)
        elif type(value) is dict:
            pending.extend(value.keys())
            pending.extend(value.values())
    return obj
