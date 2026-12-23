"""Spreadsheet-injection ("CSV/formula injection") protection for exports.

A cell whose text starts with ``=``, ``+``, ``-``, ``@`` (or a tab / carriage return) is
interpreted as a formula by Excel, LibreOffice and Google Sheets. Exports contain text that
people other than the reader control (a student's registered name, a test title, a center
name), so ``=HYPERLINK(...)`` or ``=cmd|...`` would run on a teacher's machine. Every text
value written to a spreadsheet or CSV goes through :func:`safe_cell`.

Numbers, ``Decimal``, dates and ``None`` are passed through untouched; only ``str`` is changed.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")
_LEADING_WHITESPACE = " \t\r\n\v\f\u00a0\ufeff"


def safe_cell(value: Any) -> Any:
    """Return *value* safe for Excel/CSV cells.

    - Prefixes text starting with ``= + - @`` or control/whitespace + trigger with ``'``.
    - Strips embedded ``\\r``/``\\n``/``\\t`` formula vectors at start of string.
    - Converts non-finite floats / Decimals (``NaN``, ``+Inf``, ``-Inf``) to ``0.0`` so
      Excel workbooks never corrupt formulas or charts.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else 0.0
    if isinstance(value, Decimal):
        return value if value.is_finite() else Decimal("0")
    if isinstance(value, str) and value:
        if value.startswith(FORMULA_TRIGGERS) or value.lstrip(_LEADING_WHITESPACE).startswith(FORMULA_TRIGGERS):
            return "'" + value
    return value


def safe_row(values) -> list[Any]:
    return [safe_cell(v) for v in values]

