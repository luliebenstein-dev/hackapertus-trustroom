"""Calculations Apertus writes, computed by the bank: "{= in_2026_09 + in_2026_10}" -> "CHF 22'855".

Apertus must not calculate in its head (the live tests showed wrong sums, wrong months, a total sold as an income
change). Instead it writes the calculation with placeholders, and this module computes it exactly from the unrounded
values of the slots. Only the result is shown to the customer.

What is allowed, checked before anything is computed:
- numbers, placeholders from the list, + - * / and brackets (written as text, parsed with `ast`, never evaluated);
- at least one placeholder: a calculation of bare numbers would be a figure Apertus made up;
- units must fit: CHF + CHF, CHF × number, CHF ÷ number, CHF ÷ CHF (a ratio). A bare number can't be added to an
  amount (that would smuggle in a figure) and amounts can't be multiplied with each other;
- a bare number may only be added to or taken from another bare number (e.g. "(100 - 20) / 100");
- a bare number must be one of the fixed conversions (1, 7, 12, 30, 52, 100, 365), a figure the customer wrote, or the
  count of the terms of an average ("(a + b + c) / 3"): live, Apertus made up an amount as "{= asked_1 / 3}";
- only figures of the same kind are added or subtracted (in_m1 with in_m2, one balance with another; the kind is the
  first part of the name): live, Apertus took a balance minus a price as "the amount to move";
- no division by zero, nothing that isn't a finite number, short expressions only.
Anything else is rejected with a reason, which goes into the correction round.
"""

from __future__ import annotations

import ast
import math
import re

from .insights import _fmt_chf

MAX_LENGTH = 200
MAX_NODES = 60
MAX_CONSTANT = 10_000_000
CONVERSIONS = frozenset({1.0, 7.0, 12.0, 30.0, 52.0, 100.0, 365.0})  # per month/year/week/day, percent
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


class Amount(str):
    """A formatted figure ("CHF 1'414") that also carries its exact value and unit, so calculations use the exact
    number, not the rounded text. It is a str everywhere else (shown, compared, sent as JSON)."""

    exact: float
    unit: str  # "CHF", "%" or "" (a plain number)
    per: str | None = None  # "day" or "month" if it is an amount per day or month (set for calculated results)

    def __new__(cls, text: str, exact: float, unit: str = ""):
        obj = super().__new__(cls, text)
        obj.exact, obj.unit = float(exact), unit
        return obj


def chf(x: float) -> Amount:
    return Amount(_fmt_chf(float(x)), float(x), "CHF")


def pct(share: float) -> Amount:
    """A share (0.137) shown as a percentage ("14%"); its exact value is in percent (13.7)."""
    return Amount(f"{round(float(share) * 100)}%", float(share) * 100, "%")


_CHF_TEXT = re.compile(r"CHF\s*(-?[\d'’]+(?:\.\d+)?)")
_PLAIN_TEXT = re.compile(r"-?[\d'’]+(?:\.\d+)?")
_PCT_TEXT = re.compile(r"(-?\d+(?:\.\d+)?)\s*%")


def value_of(text: str) -> tuple[float, str] | None:
    """The exact value and unit of a slot value; parsed from the text if it doesn't carry one. None: not a figure."""
    if isinstance(text, Amount):
        return text.exact, text.unit
    s = str(text).strip()
    for pattern, unit in ((_CHF_TEXT, "CHF"), (_PCT_TEXT, "%"), (_PLAIN_TEXT, "")):
        m = pattern.fullmatch(s)
        if m:
            try:
                return float(re.sub(r"[’']", "", m.group(1) if m.groups() else m.group(0))), unit
            except ValueError:
                return None
    return None


def fmt(x: float, unit: str) -> Amount:
    if unit == "CHF":
        return chf(x)
    if unit == "%":
        return Amount(f"{round(x)}%" if abs(x) >= 10 else f"{round(x, 1):g}%", x, "%")
    # A plain number (a count, a ratio): whole numbers as such, otherwise one decimal; ' as thousands separator.
    text = f"{round(x):,}" if abs(x - round(x)) < 1e-9 else f"{x:,.1f}"
    text = text.replace(",", "'")
    return Amount("0" if text in ("-0", "-0.0") else text, x, "")


class CalcError(ValueError):
    pass


def _normalise(expression: str) -> str:
    text = expression.strip()
    if text.startswith("="):
        text = text[1:]
    return text.replace("×", "*").replace("÷", "/").replace("−", "-").replace("–", "-").strip()


def kind(name: str) -> str:
    """The kind of a figure: the first part of its name (in_m1, in_last_3m_total -> "in"; balance_privatkonto ->
    "balance"). Only figures of one kind can be added or subtracted."""
    return name.split("_", 1)[0]


def _average_divisors(tree) -> set[int]:
    """The ids of constants that divide a sum of exactly that many terms: "(a + b + c) / 3"."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and isinstance(node.right, ast.Constant):
            terms, stack = 0, [node.left]
            while stack:
                n = stack.pop()
                if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
                    stack += [n.left, n.right]
                else:
                    terms += 1
            if terms >= 2 and node.right.value == terms:
                out.add(id(node.right))
    return out


def evaluate(expression: str, values: dict[str, tuple[float, str] | None],
             own_figures: frozenset[float] | set[float] = frozenset()) -> tuple[float, str, list[str]]:
    """(result, unit, names used). `values`: placeholder name -> (exact value, unit), or None if it isn't a figure.
    `own_figures`: the numbers the customer wrote in their message, which may be used as bare numbers."""
    text = _normalise(expression)
    if not text or len(text) > MAX_LENGTH:
        raise CalcError("the calculation is empty or too long")
    try:
        tree = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as error:
        raise CalcError("only placeholders, plain numbers, + - * / and brackets are allowed") from error
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise CalcError("the calculation is too long")
    used: list[str] = []
    divisors = _average_divisors(tree)

    def kinds(node) -> set[str]:
        return {kind(n.id) for n in ast.walk(node) if isinstance(n, ast.Name)}

    def walk(node) -> tuple[float, str, bool]:  # value, unit, made of constants only
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if not math.isfinite(node.value) or abs(node.value) > MAX_CONSTANT:
                raise CalcError("a number in the calculation is too large")
            value = float(node.value)
            if value not in CONVERSIONS and value not in own_figures and id(node) not in divisors:
                raise CalcError(f"the bare number {node.value:g} is not allowed: use the placeholder that holds it "
                                "(bare numbers: 12, 100 and the like, the customer's own figures, or the count of an average)")
            return value, "", True
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise CalcError(f"{{{node.id}}} is not in the list")
            v = values[node.id]
            if v is None:
                raise CalcError(f"{{{node.id}}} is not a figure (a date or a text) and can't be calculated with")
            used.append(node.id)
            # The customer's own figures ({asked_1}) count as bare numbers: "(100 - asked_1)" is fine.
            return v[0], v[1], kind(node.id) == "asked"
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            x, unit, const = walk(node.operand)
            return (-x if isinstance(node.op, ast.USub) else x), unit, const
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, ua, ca = walk(node.left)
            b, ub, cb = walk(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                if ca != cb:
                    raise CalcError("a bare number can't be added to or taken from a figure from the list")
                if ua != ub:
                    raise CalcError("only figures with the same unit can be added or subtracted (CHF with CHF)")
                mixed = kinds(node.left) | kinds(node.right)
                if len(mixed) > 1:
                    raise CalcError("only figures of the same kind can be added or subtracted (money in with money in, "
                                    f"a balance with a balance), not {' and '.join(sorted(mixed))}")
                return (a + b if isinstance(node.op, ast.Add) else a - b), ua, ca
            if isinstance(node.op, ast.Mult):
                if ua and ub:
                    raise CalcError("two amounts can't be multiplied with each other")
                return a * b, ua or ub, ca and cb
            if b == 0:
                raise CalcError("division by zero")
            if ub and ua != ub:
                raise CalcError("only an amount can be divided by an amount of the same unit")
            return a / b, ("" if ub else ua), ca and cb
        raise CalcError("only placeholders, plain numbers, + - * / and brackets are allowed")

    result, unit, _ = walk(tree)
    if not used:
        raise CalcError("a calculation needs at least one placeholder from the list")
    if not math.isfinite(result):
        raise CalcError("the result is not a number")
    return result, unit, used


def is_average_per_month(expression: str, names_means: dict[str, str]) -> bool:
    """(a + b + c) / 3 where a, b, c are amounts of single months: the result is an amount per month."""
    try:
        tree = ast.parse(_normalise(expression), mode="eval").body
    except (SyntaxError, ValueError, RecursionError):
        return False
    if not (isinstance(tree, ast.BinOp) and isinstance(tree.op, ast.Div) and isinstance(tree.right, ast.Constant)):
        return False
    terms, stack = [], [tree.left]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            stack += [node.left, node.right]
        elif isinstance(node, ast.Name):
            terms.append(node.id)
        else:
            return False
    month = re.compile(r"\b(" + "|".join(MONTHS) + r") \d{4}\b")
    return (len(terms) >= 2 and tree.right.value == len(terms) and len(set(terms)) == len(terms)
            and all(month.search(names_means.get(t, "")) for t in terms))


_PER = {"day": ("per day", "a day", "each day", "daily"), "month": ("per month", "a month", "each month", "monthly"),
        "year": ("per year", "a year", "yearly", "annual")}


def per_unit(expression: str, names_means: dict[str, str]) -> str | None:
    """'day', 'month' or 'year' if the result is an amount per day, month or year, else None.

    Only these cases are sure: an average of single months ((a + b + c) / 3); sums or differences of amounts that are
    all per day (or all per month, all per year) without any multiplication or division; and a monthly amount × 12,
    which is yearly. Anything else is not claimed, so a unit written after it is rejected."""
    if is_average_per_month(expression, names_means):
        return "month"
    try:
        tree = ast.parse(_normalise(expression), mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        return None
    body = tree.body
    if isinstance(body, ast.BinOp) and isinstance(body.op, ast.Mult):  # a monthly amount × 12 is a yearly amount
        for twelve, part in ((body.right, body.left), (body.left, body.right)):
            if isinstance(twelve, ast.Constant) and twelve.value == 12 \
                    and per_unit(ast.unparse(part), names_means) == "month":
                return "year"
    names = [n.id for n in ast.walk(tree) if isinstance(n, ast.Name)]
    if not names or any(isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Mult, ast.Div)) for n in ast.walk(tree)):
        return None
    for unit, words in _PER.items():
        if all(any(w in names_means.get(n, "").lower() for w in words) for n in names):
            return unit
    return None
