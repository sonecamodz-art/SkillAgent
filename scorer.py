"""
Scoring module.

  math    — sympy-based with robust multi-pass normalization
  code    — subprocess execution, stdout diff
  general — LLM-as-judge with JSON output

Every scorer returns (score: float 0-1, feedback: str).
Feedback is written to be ACTIONABLE for the model — not raw exceptions.
"""
import re
import subprocess
import sys
import tempfile
import textwrap

from ollama_client import chat_simple


# ── Sympy imports ─────────────────────────────────────────────────────────────
try:
    from sympy.parsing.sympy_parser import (
        parse_expr,
        standard_transformations,
        implicit_multiplication_application,
        convert_xor,
    )
    _SYMPY_TRANSFORMS = standard_transformations + (
        implicit_multiplication_application,
        convert_xor,
    )
    _SYMPY_OK = True
except ImportError:
    _SYMPY_OK = False


# ── Math ──────────────────────────────────────────────────────────────────────

def _latex_to_sympy_str(s: str) -> str:
    """Convert common LaTeX fragments to sympy-parseable strings."""
    # fractions
    s = re.sub(
        r'\\frac\{([^}]+)\}\{([^}]+)\}',
        lambda m: '(' + m.group(1) + ')/(' + m.group(2) + ')',
        s,
    )
    # roots and text
    s = re.sub(r'\\sqrt\{([^}]+)\}', lambda m: 'sqrt(' + m.group(1) + ')', s)
    s = re.sub(r'\\text\{[^}]*\}', ' ', s)
    # absolute value
    s = re.sub(r'\\left\|(.+?)\\right\|', lambda m: 'Abs(' + m.group(1) + ')', s)
    s = re.sub(r'\|([^|]+)\|', lambda m: 'Abs(' + m.group(1) + ')', s)
    # trig and log — before generic backslash strip
    for latex, sym in [
        ('ln',  'log'), ('log', 'log'),
        ('sin', 'sin'), ('cos', 'cos'), ('tan', 'tan'),
        ('exp', 'exp'), ('cot', 'cot'), ('sec', 'sec'), ('csc', 'csc'),
    ]:
        s = re.sub(r'\\' + latex + r'\b', sym, s)
    # operators
    s = re.sub(r'\\(?:cdot|times)', '*', s)
    s = re.sub(r'\\(?:left|right)[([\])]', '', s)
    # strip remaining backslashes before identifiers
    s = re.sub(r'\\([a-zA-Z]+)', r'\1', s)
    return s.strip()


def _normalize_abs(expr):
    """Substitute Abs(x) -> x assuming positive domain (standard calculus assumption)."""
    try:
        from sympy import Symbol, Abs
        x = Symbol('x')
        return expr.subs(Abs(x), x)
    except Exception:
        return expr


def _robust_sympify(raw: str):
    """
    Try multiple strategies to parse a math expression with sympy.
    Returns a sympy expression or raises ValueError.
    """
    if not _SYMPY_OK:
        raise ValueError("sympy not available")

    from sympy import sympify, Symbol

    text = _latex_to_sympy_str(raw)

    # Strategy 1: sympy parse_expr with implicit multiplication + xor conversion
    # This handles: "x cos(x)", "2x", "exp(x)(x-1)", "x^2", etc.
    try:
        from sympy import E as _E
        return parse_expr(text, transformations=_SYMPY_TRANSFORMS,
                          local_dict={'C': Symbol('C'), 'e': _E})
    except Exception:
        pass

    # Strategy 2: plain sympify (catches simple cases)
    try:
        return sympify(text, locals={'C': Symbol('C')})
    except Exception:
        pass

    # Strategy 3: sympify on original raw string (maybe it was already clean)
    try:
        return sympify(raw, locals={'C': Symbol('C')})
    except Exception:
        pass

    raise ValueError(f"Cannot parse expression: {raw!r}")


def _clean_feedback(raw_error: str, answer: str) -> str:
    """Convert a raw sympy error into an actionable hint for the model."""
    msg = raw_error.lower()
    hints = []
    if 'backslash' in msg or 'continuation' in msg or '\\' in answer:
        hints.append("Remove LaTeX backslashes (\\sin → sin, \\ln → log, \\frac{a}{b} → a/b)")
    if 'implicit' in msg or 'invalid syntax' in msg:
        hints.append("Use explicit * for all multiplication (2*x not 2x, x*cos(x) not x cos(x))")
    if 'float' in msg or 'free symbol' in msg or 'symbol' in msg.lower():
        hints.append("Use log(x) for natural log, exp(x) for e^x, keep + C as the constant")
    if not hints:
        hints.append(f"Use plain Python/SymPy syntax: no LaTeX, explicit *, ** for powers")
    return "Format error — " + "; ".join(hints) + f". Your answer was: {answer!r}"


def _split_roots(text: str) -> list:
    text = text.strip()
    for o, c in [('{', '}'), ('(', ')'), ('[', ']')]:
        if text.startswith(o) and text.endswith(c):
            text = text[1:-1].strip()
    text = re.sub(r'\b[a-zA-Z]\s*=\s*', '', text)
    parts = re.split(r'\s*(?:,|\bor\b|\band\b)\s*', text, flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def _roots_match(got_roots, want_roots) -> float:
    from sympy import N
    if not want_roots:
        return 0.0
    matched = 0
    used = [False] * len(got_roots)
    for w in want_roots:
        try:
            w_n = float(N(w))
        except Exception:
            continue
        for i, g in enumerate(got_roots):
            if used[i]:
                continue
            try:
                if abs(float(N(g)) - w_n) / (abs(w_n) + 1e-12) < 0.01:
                    matched += 1
                    used[i] = True
                    break
            except Exception:
                pass
    return matched / len(want_roots)


def _extract_math_answer(text: str) -> str:
    # 1. LaTeX \boxed{...} with nested brace support
    m = re.search(r'\\boxed\{((?:[^{}]|\{[^{}]*\})+)\}', text)
    if m:
        raw = m.group(1).strip()
        from _unit_helper import _strip_units_from_answer
        return _strip_units_from_answer(raw)
    # 2. Multiple "var = value" patterns
    assignments = re.findall(r'\b[a-zA-Z]\s*=\s*([-+]?[\d./\\]+(?:\{[^}]+\})*)', text)
    if len(assignments) >= 2:
        return ', '.join(assignments)
    # 3. Single "= value" at end of sentence/line
    m = re.search(r'=\s*([-+]?\d[\d.,/]*(?:e[-+]?\d+)?)\s*[.\n]', text, re.I)
    if m:
        return m.group(1)
    # 4. "answer/result is X"
    m = re.search(r'(?:answer|result|solution)s?\s+(?:are|is)\s+([^\n.]+)', text, re.I)
    if m:
        return m.group(1).strip()
    # 5. Last standalone number
    nums = re.findall(r'(?<!\w)([-+]?\d[\d.,]*(?:e[-+]?\d+)?)(?!\w)', text)
    return nums[-1] if nums else ''


def score_math(problem: str, response: str, expected: str) -> tuple:
    if not _SYMPY_OK:
        return score_general(problem, response, expected)

    from sympy import N, simplify

    raw = _extract_math_answer(response)
    if not raw:
        return 0.05, 'No answer found. Put your final answer inside \\boxed{} notation.'

    exp_parts = _split_roots(expected)
    got_parts = _split_roots(raw)

    # ── Multi-root ────────────────────────────────────────────────────────────
    if len(exp_parts) > 1 or len(got_parts) > 1:
        try:
            want_exprs = [_robust_sympify(p) for p in exp_parts]
            got_exprs  = [_robust_sympify(p) for p in got_parts]
        except Exception as e:
            return 0.10, _clean_feedback(str(e), raw)
        frac = _roots_match(got_exprs, want_exprs)
        if frac == 1.0:
            return 1.0,  'All roots correct.'
        elif frac >= 0.5:
            return 0.60, f'Partial: {int(frac*100)}% of expected roots matched. Expected {exp_parts}.'
        else:
            return 0.10, f'Wrong roots. Expected {exp_parts}, got {got_parts}.'

    # ── Single value ──────────────────────────────────────────────────────────
    try:
        got  = _robust_sympify(raw)
        want = _robust_sympify(expected)

        # Normalize Abs(x)->x before comparison (x>0 domain assumption in calculus)
        got  = _normalize_abs(got)
        want = _normalize_abs(want)

        diff = simplify(got - want)
        if diff == 0:
            return 1.0, 'Exact symbolic match.'

        # Accept answer that's correct up to + C (constant of integration)
        from sympy import Symbol as _CSym
        _diff_free = diff.free_symbols - {_CSym('C')}
        if len(_diff_free) == 0 and diff != 0 and not diff.is_number:
            return 0.95, 'Correct up to constant of integration (+C).'


            return 1.0, 'Exact symbolic match.'

        # Only go numeric if the expression is purely numeric
        try:
            got_n  = float(N(got))
            want_n = float(N(want))
            rel    = abs(got_n - want_n) / (abs(want_n) + 1e-12)
            if rel < 0.005:
                return 0.97, f'Numerically correct (rel error {rel:.2e})'
            elif rel < 0.02:
                return 0.80, f'Very close (rel error {rel:.2e})'
            elif rel < 0.10:
                return 0.40, f'Wrong — significant error. Expected ≈{want_n:.4g}, got ≈{got_n:.4g}'
            else:
                return 0.05, f'Very wrong. Expected {want_n:.4g}, got {got_n:.4g}'
        except (TypeError, AttributeError):
            # Symbolic expressions with free variables — diff != 0 means genuinely wrong
            return 0.10, f'Symbolic expressions differ. Got {got}, expected {want}.'

    except Exception as e:
        return 0.10, _clean_feedback(str(e), raw)


# ── Code ──────────────────────────────────────────────────────────────────────

def _extract_code(text: str) -> str:
    m = re.search(r'```(?:python)?\n(.*?)```', text, re.DOTALL)
    if m:
        return m.group(1)
    lines = text.splitlines()
    code  = [l for l in lines if re.match(r'\s*(def |import |for |while |class |if |print)', l)]
    return textwrap.dedent('\n'.join(code)) if len(code) >= 3 else ''


def score_code(problem: str, response: str, expected_output: str) -> tuple:
    code = _extract_code(response)
    if not code:
        return 0.05, 'No Python code block found. Wrap your solution in ```python``` fences.'

    try:
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as f:
            f.write(code)
            fname = f.name
        result = subprocess.run(
            [sys.executable, fname],
            capture_output=True, text=True, timeout=15,
        )
    except subprocess.TimeoutExpired:
        return 0.0, 'Code timed out (>15s). Check for infinite loops.'
    except Exception as e:
        return 0.0, f'Execution error: {e}'

    if result.returncode != 0:
        err = result.stderr.strip()[-300:]
        return 0.10, f'Runtime error:\n{err}'

    actual   = result.stdout.strip()
    expected = expected_output.strip()

    if actual == expected:
        return 1.0, 'Output matches exactly.'

    exp_lines = [l.strip() for l in expected.splitlines() if l.strip()]
    act_lines = [l.strip() for l in actual.splitlines()   if l.strip()]
    if exp_lines:
        hits    = sum(1 for l in exp_lines if l in act_lines)
        overlap = hits / len(exp_lines)
        if overlap > 0:
            return overlap * 0.85, (
                f'Partial match ({hits}/{len(exp_lines)} lines). '
                f'Expected:\n{expected}\nGot:\n{actual}'
            )

    return 0.10, f'Wrong output.\nExpected: {expected!r}\nGot:      {actual!r}'


# ── General (LLM-as-judge) ────────────────────────────────────────────────────

def score_general(problem: str, response: str, expected: str) -> tuple:
    prompt = (
        'You are a strict, fair grader. Score this response.\n\n'
        'PROBLEM:\n' + problem + '\n\n'
        'GRADING CRITERIA:\n' + expected + '\n\n'
        'RESPONSE:\n' + response + '\n\n'
        'Score 0.0 (completely wrong) to 1.0 (perfect). '
        'Only deduct for missing or incorrect content, not style.\n'
        'Reply ONLY with valid JSON: {"score": 0.85, "feedback": "..."}'
    )
    raw = chat_simple(prompt, system='You are a precise grader. Output only valid JSON.', thinking=False)
    try:
        import json
        m    = re.search(r'\{[^}]+\}', raw, re.DOTALL)
        data = json.loads(m.group()) if m else {}
        s    = max(0.0, min(1.0, float(data.get('score', 0.0))))
        return s, data.get('feedback', 'No feedback.')
    except Exception:
        return 0.0, f'Grader failed. Raw: {raw[:200]}'


# ── Dispatcher ────────────────────────────────────────────────────────────────

def score(problem_type: str, problem: str, response: str, expected: str) -> tuple:
    pt = problem_type.lower()
    if pt == 'math':
        return score_math(problem, response, expected)
    elif pt == 'code':
        return score_code(problem, response, expected)
    else:
        return score_general(problem, response, expected)
