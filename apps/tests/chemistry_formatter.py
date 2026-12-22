"""Deterministic Chemistry auto-formatter for Teacher Fast Paster & Smart Builder 3.0.

Converts plain-text chemical notation (``H2SO4``, ``Fe3+``, ``SO4 2-``,
``Ca(OH)2``, ``->``, ``<=>``) into Unicode subscripts, superscripts, and
reaction arrows without corrupting normal prose, grades (``B+``, ``C+``),
CEFR levels (``A1``–``C2``), vitamins (``B12``), years, or question numbers.
"""

from __future__ import annotations

import copy
import re
from typing import Any

_SUB_MAP = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP_MAP = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")

# Complete 118-element IUPAC symbol set
_IUPAC_ELEMENTS = frozenset({
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
    "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
    "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
    "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
})

# Homonuclear molecules safe to format even as a standalone single-element token
_HOMONUCLEAR_MOLECULES = frozenset({
    "H2", "O2", "O3", "N2", "F2", "Cl2", "Br2", "I2", "P4", "S8",
})

# Single-element ions allowed with bare +/- (prevents touching B+, C+ grade labels)
_SINGLE_ELEMENT_UNIT_IONS = frozenset({
    "H+", "H-", "Li+", "Na+", "K+", "Rb+", "Cs+", "Ag+", "Cu+", "Au+",
    "F-", "Cl-", "Br-", "I-",
})

# Multi-valent single-element ions (with explicit digit 2..7 + sign)
_SINGLE_ELEMENT_MULTI_ION_RE = re.compile(
    r"^(?P<coef>\d{1,2})?(?P<el>[A-Z][a-z]?)(?:\^(?P<ch1>[2-7][+-])|(?P<ch2>[2-7][+-]))$"
)

# Token splitter for formula chunks: element or parenthesized group + optional count
_CHEM_SEGMENT_RE = re.compile(r"([A-Z][a-z]?|\(|\))(\d*)")

# Protected standalone labels (CEFR, vitamins, grades, question tags)
_PROTECTED_TOKENS = frozenset({
    "A1", "A2", "B1", "B2", "C1", "C2", "B6", "B12", "D3", "K1", "K2",
    "A+", "B+", "C+", "D+", "A-", "B-", "C-",
})

# Reaction arrows (avoiding HTML comments <!-- / -->)
_EQ_ARROW_RE = re.compile(r"(?<!<)(?:<=>|<->)(?!>)")
_RIGHT_ARROW_RE = re.compile(r"(?<!-)(?<!<)->(?!>)")
_LEFT_ARROW_RE = re.compile(r"(?<!<)<-(?!-)(?!>)")

# Spaced multi-valent ion like "SO4 2-" or "Fe 3+" (never bare " + " reaction operator)
_SPACED_ION_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?P<base>(?:\d{1,2})?(?:[A-Z][a-z]?\d*|\([A-Za-z0-9]+\)\d*)+)\s+(?P<charge>[2-7][+-])(?![A-Za-z0-9>])"
)

# Candidate chemical token (may carry optional leading stoichiometric coefficient and trailing charge)
_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_/.])(?P<token>(?:\d{1,2})?(?:[A-Z][a-z]?\d*|\([A-Za-z0-9]+\)\d*)+(?:\^[1-7]?[+-]|\([1-7]?[+-]\)|[1-7]?[+-])?)(?![A-Za-z0-9_])"
)


def _parse_formula_body(body: str) -> tuple[bool, int, str]:
    """Validate that *body* consists strictly of IUPAC elements, balanced parens, and counts.

    Returns ``(is_valid, element_count, formatted_body)``.
    """
    pos = 0
    depth = 0
    el_count = 0
    out: list[str] = []
    n = len(body)
    while pos < n:
        m = _CHEM_SEGMENT_RE.match(body, pos)
        if not m:
            return False, 0, body
        sym, digits = m.group(1), m.group(2)
        pos = m.end()
        if sym == "(":
            if digits:
                return False, 0, body
            depth += 1
            out.append("(")
        elif sym == ")":
            depth -= 1
            if depth < 0:
                return False, 0, body
            out.append(")" + digits.translate(_SUB_MAP))
        else:
            if sym not in _IUPAC_ELEMENTS:
                return False, 0, body
            el_count += 1
            out.append(sym + digits.translate(_SUB_MAP))
    if depth != 0 or el_count == 0:
        return False, 0, body
    return True, el_count, "".join(out)


def _format_single_token(token: str) -> str:
    if token in _PROTECTED_TOKENS:
        return token

    # Case 1: single-element multi-valent ion (e.g. Fe3+, Fe^3+, Cu2+, O2-)
    m_ion = _SINGLE_ELEMENT_MULTI_ION_RE.match(token)
    if m_ion and m_ion.group("el") in _IUPAC_ELEMENTS:
        coef = m_ion.group("coef") or ""
        charge = m_ion.group("ch1") or m_ion.group("ch2")
        return f"{coef}{m_ion.group('el')}{charge.translate(_SUP_MAP)}"

    # Extract optional leading stoichiometric coefficient (e.g. "2H2O", "3O2")
    coef = ""
    rest = token
    m_coef = re.match(r"^(\d{1,2})([A-Z(].*)$", rest)
    if m_coef:
        coef, rest = m_coef.group(1), m_coef.group(2)

    # Extract optional trailing charge: "^2-", "(2-)", "+", "-"
    charge = ""
    m_ch = re.search(r"(?:\^([1-7]?[+-])|\(([1-7]?[+-])\)|([+-]))$", rest)
    if m_ch:
        charge = m_ch.group(1) or m_ch.group(2) or m_ch.group(3)
        rest = rest[: m_ch.start()]

    if not rest:
        return token

    # Single-element bare unit ion (e.g. H+, Na+, Cl-)
    if not coef and charge in ("+", "-") and f"{rest}{charge}" in _SINGLE_ELEMENT_UNIT_IONS:
        return f"{rest}{charge.translate(_SUP_MAP)}"

    # Standalone homonuclear molecule (e.g. H2, O2, N2, Cl2, 2H2)
    if not charge and rest in _HOMONUCLEAR_MOLECULES:
        ok, _cnt, fmt = _parse_formula_body(rest)
        if ok:
            return f"{coef}{fmt}"

    # Multi-element formula (must have >=2 element symbols AND either a digit, paren, or charge)
    has_digit_or_charge = bool(charge) or any(ch.isdigit() for ch in rest)
    if not has_digit_or_charge:
        return token

    ok, el_count, formatted = _parse_formula_body(rest)
    if not ok:
        return token
    if el_count < 2:
        if charge and f"{rest}{charge}" in _SINGLE_ELEMENT_UNIT_IONS:
            return f"{coef}{formatted}{charge.translate(_SUP_MAP)}"
        return token

    sup = charge.translate(_SUP_MAP) if charge else ""
    return f"{coef}{formatted}{sup}"


def format_chemistry_text(text: str) -> dict[str, Any]:
    """Format plain-text chemical formulas and reaction arrows in *text*.

    Returns ``{"text": formatted_text, "replacements": int, "changed": bool}``.
    """
    if not isinstance(text, str) or not text:
        return {"text": text or "", "replacements": 0, "changed": False}

    replacements = 0
    out = text

    # 1. Reaction arrows FIRST so "->" is never confused with a trailing "-" sign
    out, n_eq = _EQ_ARROW_RE.subn("⇌", out)
    out, n_r = _RIGHT_ARROW_RE.subn("→", out)
    out, n_l = _LEFT_ARROW_RE.subn("←", out)
    replacements += n_eq + n_r + n_l

    # 2. Spaced multi-valent ions: "SO4 2-" -> "SO₄²⁻", "Fe 3+" -> "Fe³⁺"
    def _spaced_ion_repl(m: re.Match[str]) -> str:
        nonlocal replacements
        base = m.group("base")
        charge = m.group("charge")
        if base in _PROTECTED_TOKENS:
            return m.group(0)
        coef = ""
        body = base
        mc = re.match(r"^(\d{1,2})([A-Z(].*)$", body)
        if mc:
            coef, body = mc.group(1), mc.group(2)
        ok, el_count, fmt = _parse_formula_body(body)
        if not ok:
            return m.group(0)
        if el_count == 1 and any(ch.isdigit() for ch in body):
            return m.group(0)
        replacements += 1
        return f"{coef}{fmt}{charge.translate(_SUP_MAP)}"

    out = _SPACED_ION_RE.sub(_spaced_ion_repl, out)

    # 3. Chemical formulas and attached ions
    def _tok_repl(m: re.Match[str]) -> str:
        nonlocal replacements
        tok = m.group("token")
        formatted = _format_single_token(tok)
        if formatted != tok:
            replacements += 1
        return formatted

    out = _TOKEN_RE.sub(_tok_repl, out)

    return {
        "text": out,
        "replacements": replacements,
        "changed": out != text,
    }


def format_chemistry_blocks(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a deep-copied block list with chemistry notation formatted across passages, prompts, options, explanations."""
    cloned = copy.deepcopy(blocks or [])
    total_replacements = 0

    def _fmt(val: Any) -> Any:
        nonlocal total_replacements
        if not isinstance(val, str) or not val:
            return val
        res = format_chemistry_text(val)
        total_replacements += res["replacements"]
        return res["text"]

    for block in cloned:
        if not isinstance(block, dict):
            continue
        for key in ("title", "instructions", "passage", "gap_text"):
            if key in block and isinstance(block[key], str):
                block[key] = _fmt(block[key])
        if isinstance(block.get("options"), list):
            block["options"] = [_fmt(o) for o in block["options"]]
        for q in block.get("questions") or []:
            if not isinstance(q, dict):
                continue
            for key in ("text", "explanation"):
                if key in q and isinstance(q[key], str):
                    q[key] = _fmt(q[key])
            if isinstance(q.get("options"), list):
                q["options"] = [_fmt(o) for o in q["options"]]
            if isinstance(q.get("subparts"), list):
                q["subparts"] = [_fmt(sp) for sp in q["subparts"]]
    return {
        "blocks": cloned,
        "replacements": total_replacements,
        "changed": total_replacements > 0,
    }


__all__ = ["format_chemistry_blocks", "format_chemistry_text"]
