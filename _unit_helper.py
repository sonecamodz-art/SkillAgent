
import re as _re

def _strip_units_from_answer(raw):
    raw = _re.sub(r'\s*\\text\{[^}]*\}(?:\^?\{?[\d]+\}?)?', '', raw)
    raw = _re.sub(r'\s+(?!C\b)(?!x\b)(?!y\b)(?!z\b)[a-zA-Z]{1,3}(?:[\xb2\xb3]|\^[0-9]+)?(?:/[a-zA-Z]{1,3})?\s*$', '', raw)
    return raw.strip()
