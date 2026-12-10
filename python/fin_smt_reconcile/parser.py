from decimal import Decimal, InvalidOperation
import re
from typing import Sequence

_CURRENCY_RE = re.compile(r"[$€£¥]")
_DASH_ONLY_RE = re.compile(r"^[\-\u2013\u2014]+$")
_INVISIBLE_SPACE_TRANS = str.maketrans({
    "\u200b": "",
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
    "\xa0": "",
    "\u2009": "",
    "\u2212": "-",
})


def parse_accounting_decimal(raw: str, *, empty_as_zero: bool = True) -> Decimal:
    """Parse an OCR/financial table cell string into a Decimal.

    Supports parenthesized negatives (e.g. "(1,234.50)" -> Decimal("-1234.50")),
    thousands separators, common currency symbols, invisible OCR spacing, and dash zeros.
    """
    normalized = raw.translate(_INVISIBLE_SPACE_TRANS)
    cleaned = _CURRENCY_RE.sub("", normalized).strip()
    cleaned = re.sub(r",\s+", ",", cleaned)
    if not cleaned or _DASH_ONLY_RE.match(cleaned):
        if empty_as_zero:
            return Decimal("0.00")
        raise ValueError(f"Empty or dash-only accounting cell: {raw!r}")

    is_negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_negative = True
        cleaned = cleaned[1:-1].strip()

    cleaned = cleaned.replace(",", "").strip()
    if is_negative and (cleaned.startswith("-") or cleaned.startswith("+")):
        raise ValueError(f"Ambiguous sign in bracketed accounting value: {raw!r}")

    if not cleaned or _DASH_ONLY_RE.match(cleaned):
        if empty_as_zero:
            return Decimal("0.00")
        raise ValueError(f"Empty or dash-only accounting cell: {raw!r}")

    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid accounting numeric cell: {raw!r}") from exc

    return -value if is_negative else value


def parse_grid_matrix(
    grid: Sequence[Sequence[str]],
    *,
    label_cols: int = 1,
    empty_as_zero: bool = True,
) -> list[list[Decimal]]:
    """Convert string rows from SpatialTableIndex.reconstruct_grid into Decimals."""
    if label_cols < 0:
        raise ValueError(f"label_cols must be non-negative, got {label_cols}")
    return [
        [parse_accounting_decimal(cell, empty_as_zero=empty_as_zero) for cell in row[label_cols:]]
        for row in grid
    ]
