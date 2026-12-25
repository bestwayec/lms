"""Zero-Eval AST math/chemistry evaluator, 7-variant Uzbek canonicalizer, and PCM item scorer.

Strictly uses Python ``ast.parse(..., mode='eval')`` with an explicit node
whitelist. Never invokes ``eval``, ``exec``, ``compile``, or SymPy parsers.
"""

from __future__ import annotations

import ast
import math
import operator
import re
import unicodedata
from typing import Any, Mapping

_MAX_EXPR_LEN = 128
_MAX_AST_NODES = 48
_MAX_BASE = 1e6
_MAX_EXP = 20.0
_MAX_RESULT_ABS = 1e12

_BINARY_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_FUNCS = {
    "sqrt": math.sqrt,
}

_SAFE_CONSTS = {
    "pi": math.pi,
}

# All 7 apostrophe/prime variants unified to ASCII apostrophe (')
_UZ_APOSTROPHE_MAP = str.maketrans(
    {
        "\u02bb": "'",  # ʻ modifier letter turned comma
        "\u02bc": "'",  # ʼ modifier letter apostrophe
        "\u2018": "'",  # ‘ left single quotation mark
        "\u2019": "'",  # ’ right single quotation mark
        "'": "'",       # ' ASCII apostrophe
        "`": "'",       # ` grave accent / backtick
        "\u2032": "'",  # ′ prime
        "\u00b4": "'",  # ´ acute accent
        "\u02b9": "'",  # ʹ modifier letter prime
    }
)

_SUB_SUPER_MAP = str.maketrans(
    "₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻",
    "01234567890123456789+-",
)

_TRAILING_UNIT_RE = re.compile(
    r"\s*(?:g/mol|mol/l|mol|gr|kg|mg|sm|mm|km|m/s\^?2|m/s|ml|l|g|%)\s*$",
    re.IGNORECASE,
)

_OUTER_PUNCT_RE = re.compile(r"^[\s.,;:!?\"«»()\[\]{}]+|[\s.,;:!?\"«»()\[\]{}]+$")


def _preprocess_math(raw: str) -> str:
    s = unicodedata.normalize("NFKC", str(raw or "")).strip()
    if not s or len(s) > _MAX_EXPR_LEN:
        return ""
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("×", "*").replace("·", "*").replace("⋅", "*")
    s = s.replace("÷", "/")
    s = s.replace("√", "sqrt")
    s = _TRAILING_UNIT_RE.sub("", s)
    # Comma decimals (0,5 -> 0.5)
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    s = s.replace(" ", "")
    return s


def _eval_node(node: ast.AST, power_depth: int = 0) -> float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("Unsupported constant")
        val = float(node.value)
        if not math.isfinite(val) or abs(val) > _MAX_RESULT_ABS:
            raise ValueError("Numeric bound exceeded")
        return val

    if isinstance(node, ast.Name):
        if node.id in _SAFE_CONSTS:
            return _SAFE_CONSTS[node.id]
        raise ValueError("Disallowed identifier")

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError("Disallowed unary operator")
        return float(op_fn(_eval_node(node.operand, power_depth)))

    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Pow):
            # Reject nested exponent towers such as 9**9**9 immediately
            if power_depth >= 1 or isinstance(node.right, ast.BinOp) and isinstance(node.right.op, ast.Pow):
                raise ValueError("Nested exponent rejected")
            base = _eval_node(node.left, power_depth + 1)
            exp = _eval_node(node.right, power_depth + 1)
            if abs(base) > _MAX_BASE or abs(exp) > _MAX_EXP:
                raise ValueError("Power bound exceeded")
            if base < 0 and abs(exp - round(exp)) > 1e-12:
                raise ValueError("Complex power rejected")
            val = float(math.pow(base, exp))
            if not math.isfinite(val) or abs(val) > _MAX_RESULT_ABS:
                raise ValueError("Result overflow")
            return val

        op_fn = _BINARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError("Disallowed binary operator")
        left = _eval_node(node.left, power_depth)
        right = _eval_node(node.right, power_depth)
        if isinstance(node.op, ast.Div) and abs(right) < 1e-15:
            raise ValueError("Division by zero")
        val = float(op_fn(left, right))
        if not math.isfinite(val) or abs(val) > _MAX_RESULT_ABS:
            raise ValueError("Result overflow")
        return val

    if isinstance(node, ast.Call):
        if (
            not isinstance(node.func, ast.Name)
            or node.func.id not in _SAFE_FUNCS
            or len(node.args) != 1
            or node.keywords
        ):
            raise ValueError("Disallowed function call")
        arg = _eval_node(node.args[0], power_depth)
        if arg < 0:
            raise ValueError("Negative sqrt domain")
        val = float(_SAFE_FUNCS[node.func.id](arg))
        if not math.isfinite(val):
            raise ValueError("Non-finite function result")
        return val

    raise ValueError("Disallowed AST node")


def safe_eval_math(expr: str | None) -> float | None:
    """Safely evaluate a bounded arithmetic expression using AST whitelist only."""
    cleaned = _preprocess_math(str(expr or ""))
    if not cleaned:
        return None
    # Quick defense: reject attribute access, quotes, semicolons, underscores
    if any(ch in cleaned for ch in ("_", "'", '"', ";", "[", "]", "{", "}", "\\", "\n", "\r")):
        return None
    try:
        tree = ast.parse(cleaned, mode="eval")
        node_count = sum(1 for _ in ast.walk(tree))
        if node_count > _MAX_AST_NODES:
            return None
        val = _eval_node(tree.body)
        return val if math.isfinite(val) else None
    except Exception:
        return None


def numeric_answers_match(
    student_raw: Any,
    key_raw: Any,
    *,
    rel_tol: float = 1e-4,
    abs_tol: float = 1e-4,
) -> bool:
    """Compare two numeric/math expressions safely without eval."""
    sv = safe_eval_math(str(student_raw or ""))
    kv = safe_eval_math(str(key_raw or ""))
    if sv is None or kv is None:
        return False
    return math.isclose(sv, kv, rel_tol=rel_tol, abs_tol=abs_tol)


def canonicalize_uzbek_text(raw: Any) -> str:
    """Canonicalize Uzbek text across all 7 apostrophe variants, NFKC, whitespace, casefold."""
    s = unicodedata.normalize("NFKC", str(raw or ""))
    s = s.translate(_UZ_APOSTROPHE_MAP)
    s = re.sub(r"\s+", " ", s).strip()
    s = _OUTER_PUNCT_RE.sub("", s)
    return s.casefold()


def canonicalize_chemistry_text(raw: Any) -> str:
    """Normalize chemistry formulas (H₂SO₄ -> h2so4, Fe³⁺ -> fe3+) and trailing units."""
    s = unicodedata.normalize("NFKC", str(raw or "")).translate(_SUB_SUPER_MAP)
    s = s.translate(_UZ_APOSTROPHE_MAP)
    s = _TRAILING_UNIT_RE.sub("", s.strip())
    s = re.sub(r"\s+", "", s)
    return s.casefold()


def single_answer_matches(
    submitted: Any,
    accepted: str | list[str] | tuple[str, ...],
    *,
    subject: str = "ona_tili",
    rel_tol: float = 1e-4,
    abs_tol: float = 1e-4,
) -> bool:
    """Match a student short answer against accepted key(s) using safe AST / canonicalizers."""
    candidates = [accepted] if isinstance(accepted, str) else list(accepted or [])
    if submitted is None or not candidates:
        return False
    sub_str = str(submitted).strip()
    if not sub_str:
        return False

    subj = str(subject or "").strip().lower()
    if subj in ("matematika", "math", "fizika", "physics", "kimyo", "chemistry"):
        for cand in candidates:
            if numeric_answers_match(sub_str, cand, rel_tol=rel_tol, abs_tol=abs_tol):
                return True

    if subj in ("kimyo", "chemistry"):
        sub_chem = canonicalize_chemistry_text(sub_str)
        if sub_chem and any(sub_chem == canonicalize_chemistry_text(c) for c in candidates):
            return True

    sub_uz = canonicalize_uzbek_text(sub_str)
    return bool(sub_uz and any(sub_uz == canonicalize_uzbek_text(c) for c in candidates))


def score_item_pcm(
    student_answer: Any,
    answer_key: Any,
    *,
    item_type: str = "binary",
    subject: str = "ona_tili",
    max_points: int | None = None,
) -> tuple[int, int, dict[str, int]]:
    """Score a binary Y-1 (0..1), 33-35 matching (0..3), or 36a-45b dual open (0..2) item.

    Returns ``(points_earned, max_points, part_breakdown)``.
    """
    itype = str(item_type or "binary").strip().lower()

    if itype in ("matching", "matching_33_35"):
        key_map: Mapping[str, Any] = answer_key if isinstance(answer_key, Mapping) else {}
        sub_map: Mapping[str, Any] = student_answer if isinstance(student_answer, Mapping) else {}
        cap = int(max_points if max_points is not None else (len(key_map) or 3))
        breakdown: dict[str, int] = {}
        earned = 0
        for k, expected in key_map.items():
            got = str(sub_map.get(k, "") or "").strip().upper()
            exp = str(expected or "").strip().upper()
            ok = 1 if (got and got == exp) else 0
            breakdown[str(k)] = ok
            earned += ok
        return min(cap, earned), cap, breakdown

    if itype in ("dual_open", "dual_open_36_45", "multipart"):
        key_map = answer_key if isinstance(answer_key, Mapping) else {}
        sub_map = student_answer if isinstance(student_answer, Mapping) else {}
        if not key_map and isinstance(answer_key, str) and "|" in answer_key:
            ka, kb = answer_key.split("|", 1)
            key_map = {"a": ka.strip(), "b": kb.strip()}
        if not sub_map and isinstance(student_answer, str) and "|" in student_answer:
            sa, sb = student_answer.split("|", 1)
            sub_map = {"a": sa.strip(), "b": sb.strip()}
        cap = int(max_points if max_points is not None else (len(key_map) or 2))
        breakdown = {}
        earned = 0
        for k, expected in key_map.items():
            ok = 1 if single_answer_matches(sub_map.get(k), expected, subject=subject) else 0
            breakdown[str(k)] = ok
            earned += ok
        return min(cap, earned), cap, breakdown

    # Binary Y-1
    cap = int(max_points if max_points is not None else 1)
    ok = 1 if single_answer_matches(student_answer, answer_key, subject=subject) else 0
    return (cap if ok else 0), cap, {"value": ok}
