"""
Core learning loop.

Improvements over v1:
  - Adaptive MAX_ATTEMPTS: fewer retries when relevant skills already cover the domain
  - Attempt diversity: retry messages escalate from "fix it" → "try differently" → "start over"
  - Quality gate: distilled skills are scored before saving; low-quality ones get a re-distill
  - Cleaner logging with color support
"""
import json
import re

from config import (
    MAX_ATTEMPTS, MIN_IMPROVEMENT_TO_SAVE, MIN_FINAL_SCORE_TO_SAVE,
    EARLY_EXIT_SCORE, ADAPTIVE_ATTEMPTS, MIN_ATTEMPTS,
    QUALITY_GATE_ENABLED, MIN_SKILL_QUALITY_SCORE,
)
from ollama_client import chat, chat_simple
import scorer
import skill_store
from colors import (
    score_color, score_badge, bar as score_bar,
    section, success, warn, error as err_msg, info,
    GREEN, YELLOW, RED, CYAN, DIM, BRIGHT, RESET,
)

def _to_str(val) -> str:
    """Safely convert any JSON value to a plain string."""
    if val is None:
        return ""
    if isinstance(val, list):
        return " ".join(str(v) for v in val)
    return str(val)




# ── Prompt builders ───────────────────────────────────────────────────────────

def _system_prompt(retrieved_skills: list) -> str:
    base = (
        "You are an expert problem-solver.\n"
        "Think step by step. Show your work.\n"
        "For MATH: put your final answer in \\boxed{} using plain Python/SymPy syntax "
        "(log not ln, exp(x) not e^x, use explicit * for all multiplication).\n"
        "For CODE: wrap your solution in ```python``` fences and print ONLY the required output "
        "— no labels, no extra text, no verification prints.\n"
    )
    if not retrieved_skills:
        return base

    base += "\n=== SKILLS FROM PRIOR LEARNING ===\n"
    for i, skill in enumerate(retrieved_skills, 1):
        base += (
            f"\n[Skill {i}] {skill['name']}\n"
            f"Applies to: {', '.join(skill.get('tags', []))}\n"
            f"Strategy:\n{skill['strategy'] if isinstance(skill.get('strategy'), str) else str(skill.get('strategy', ''))}\n"
        )
        if skill.get("key_insight"):
            base += f"Key insight: {skill['key_insight']}\n"
        if skill.get("common_mistakes"):
            base += f"Avoid: {skill['common_mistakes']}\n"
    base += "===================================\n"
    return base


# Escalating retry messages
_RETRY_MESSAGES = [
    # attempt 2 — targeted fix
    "Score: {score:.1%}\nFeedback: {feedback}\n\n"
    "Analyse the feedback carefully and correct your approach.",

    # attempt 3 — try differently
    "Score: {score:.1%}\nFeedback: {feedback}\n\n"
    "Your previous approach is not working. Try a completely different method.",

    # attempt 4 — start fresh
    "Score: {score:.1%}\nFeedback: {feedback}\n\n"
    "Start entirely from scratch. Ignore everything you did before. "
    "Focus only on what the problem actually asks for.",

    # attempt 5 — strip it down
    "Score: {score:.1%}\nFeedback: {feedback}\n\n"
    "Final attempt. Be minimal: solve the core problem, produce exactly the required output, nothing else.",
]


def _retry_messages(problem: str, history: list) -> list:
    messages = [{"role": "user", "content": problem}]
    for i, attempt in enumerate(history):
        messages.append({"role": "assistant", "content": attempt["response"]})
        template_idx = min(i, len(_RETRY_MESSAGES) - 1)
        msg = _RETRY_MESSAGES[template_idx].format(
            score=attempt["score"],
            feedback=attempt["feedback"],
        )
        messages.append({"role": "user", "content": msg})
    return messages


# ── Adaptive attempts ─────────────────────────────────────────────────────────

def _effective_max_attempts(retrieved: list, problem_type: str) -> int:
    """
    Reduce MAX_ATTEMPTS when strong relevant skills are already loaded.
    General problems are exempt — LLM judge variance warrants more retries.
    """
    if not ADAPTIVE_ATTEMPTS or problem_type == "general":
        return MAX_ATTEMPTS
    n = len(retrieved)
    if n >= 3:
        return max(MIN_ATTEMPTS, MAX_ATTEMPTS - 2)
    elif n >= 1:
        return max(MIN_ATTEMPTS, MAX_ATTEMPTS - 1)
    return MAX_ATTEMPTS


# ── Skill quality gate ────────────────────────────────────────────────────────

def _score_skill_quality(skill: dict) -> float:
    """
    Heuristic quality score 0-1 for a distilled skill.
    Checks: strategy length, structured steps, actionable language, key insight.
    """
    strategy    = _to_str(skill.get("strategy"))
    key_insight = _to_str(skill.get("key_insight"))

    score = 0.0

    # Length — longer strategies tend to be more actionable
    if len(strategy) > 300:   score += 0.30
    elif len(strategy) > 150: score += 0.20
    elif len(strategy) > 80:  score += 0.10

    # Numbered/structured steps
    if re.search(r'^\s*\d+[.)]\s', strategy, re.MULTILINE): score += 0.20

    # Actionable language
    action_words = ['use', 'ensure', 'apply', 'avoid', 'always', 'never',
                    'when', 'if', 'convert', 'replace', 'write', 'format']
    hits = sum(1 for w in action_words if w in strategy.lower())
    score += min(0.25, hits * 0.05)

    # Key insight exists and is specific
    if key_insight and len(key_insight) > 40: score += 0.25

    return min(1.0, score)


# ── Skill distillation ────────────────────────────────────────────────────────

def _distill_skill(
    problem:       str,
    problem_type:  str,
    history:       list,
    best_response: str,
    initial_score: float,
    final_score:   float,
) -> dict:
    trajectory = "\n".join(
        f"Attempt {a['attempt']}: score={a['score']:.1%} — {a['feedback'][:120]}"
        for a in history
    )

    prompt = f"""You improved on a problem from {initial_score:.1%} to {final_score:.1%}.

PROBLEM TYPE: {problem_type}

PROBLEM:
{problem}

ATTEMPT TRAJECTORY:
{trajectory}

BEST RESPONSE:
{best_response}

Distill what you learned into a REUSABLE, GENERALIZABLE skill for solving SIMILAR problems.
Be specific. Include numbered steps. Avoid vague advice like "be careful with formatting."

Output ONLY valid JSON — no preamble, no fences:
{{
  "name": "snake_case_skill_name",
  "description": "One sentence: what type of problems this skill handles.",
  "tags": ["tag1", "tag2", "tag3"],
  "problem_type": "{problem_type}",
  "strategy": "Numbered step-by-step strategy. Be specific and actionable.",
  "key_insight": "The single most important thing that made the difference.",
  "common_mistakes": "What approaches failed and exactly why."
}}"""

    raw = chat_simple(
        prompt,
        system="You are a knowledge distillation expert. Output only valid JSON.",
        thinking=False,
    )

    try:
        raw_clean = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip())
        m         = re.search(r'\{.*\}', raw_clean, re.DOTALL)
        if m:
            skill = json.loads(m.group())
            skill["score_history"] = {
                "initial":     round(initial_score, 3),
                "final":       round(final_score, 3),
                "improvement": round(final_score - initial_score, 3),
            }
            skill["use_count"] = 0
            for key in ("name", "description", "tags", "strategy"):
                if key not in skill:
                    raise ValueError(f"Missing field: {key}")
            return skill
    except Exception as e:
        print(f"  {warn(f'Skill distillation parse error: {e}. Using fallback.')}")

    return {
        "name":            f"{problem_type}_learned_strategy",
        "description":     f"Learned strategy for a {problem_type} problem.",
        "tags":            [problem_type],
        "problem_type":    problem_type,
        "strategy":        best_response[:600],
        "key_insight":     "See strategy.",
        "common_mistakes": "Unknown.",
        "score_history": {
            "initial":     round(initial_score, 3),
            "final":       round(final_score, 3),
            "improvement": round(final_score - initial_score, 3),
        },
        "use_count": 0,
    }


def _quality_gate(skill: dict, problem: str, problem_type: str,
                  history: list, best_response: str,
                  initial_score: float, final_score: float) -> dict:
    """
    Score skill quality. If below threshold, attempt one re-distillation.
    Always returns a skill (never blocks saving entirely).
    """
    if not QUALITY_GATE_ENABLED:
        return skill

    q = _score_skill_quality(skill)
    if q >= MIN_SKILL_QUALITY_SCORE:
        return skill

    print(f"  {warn(f'Skill quality {q:.0%} below threshold — re-distilling...')}")
    new_skill = _distill_skill(
        problem, problem_type, history, best_response, initial_score, final_score
    )
    new_q = _score_skill_quality(new_skill)
    if new_q >= q:
        print(f"  {success(f'Re-distilled quality: {new_q:.0%}')}")
        return new_skill

    print(f"  {warn(f'Re-distill did not improve quality ({new_q:.0%}). Keeping original.')}")
    return skill


# ── Main entry point ──────────────────────────────────────────────────────────

def learn(
    problem:      str,
    expected:     str,
    problem_type: str  = "general",
    verbose:      bool = True,
) -> dict:
    def log(msg: str):
        if verbose:
            print(msg)

    SEP = f"{CYAN}{'─' * 60}{RESET}"
    log(f"\n{SEP}")
    log(f"  {BRIGHT}Problem type{RESET} : {problem_type}")

    # Retrieve skills + determine attempt budget
    retrieved     = skill_store.search(f"{problem_type} {problem}")
    eff_attempts  = _effective_max_attempts(retrieved, problem_type)
    system        = _system_prompt(retrieved)

    log(f"  {BRIGHT}Max attempts {RESET} : {eff_attempts}"
        + (f"  {DIM}(reduced — {len(retrieved)} relevant skill(s) loaded){RESET}"
           if eff_attempts < MAX_ATTEMPTS else ""))
    log(SEP)

    history:       list  = []
    best_score:    float = -1.0
    best_response: str   = ""

    for attempt_num in range(1, eff_attempts + 1):
        log(f"\n{CYAN}── Attempt {attempt_num}/{eff_attempts} ──{RESET}")

        messages = (
            [{"role": "user", "content": problem}]
            if attempt_num == 1
            else _retry_messages(problem, history)
        )

        think, response = chat(messages, system=system)

        if think and verbose:
            preview = think[:350].replace("\n", " ")
            log(f"{DIM}[Thinking] {preview}{'…' if len(think) > 350 else ''}{RESET}")

        score_val, feedback = scorer.score(problem_type, problem, response, expected)
        col = score_color(score_val)
        log(f"  Score: {col}{score_val:.1%}{RESET}  |  {DIM}{feedback[:90]}{RESET}")

        entry = {
            "attempt":       attempt_num,
            "response":      response,
            "score":         score_val,
            "feedback":      feedback,
            "thinking_used": bool(think),
        }
        history.append(entry)

        if score_val > best_score:
            best_score    = score_val
            best_response = response

        if score_val >= EARLY_EXIT_SCORE:
            log(f"  {success('Near-perfect score — stopping early.')}")
            break

    # Results
    initial_score = history[0]["score"]
    improvement   = best_score - initial_score

    log(f"\n{SEP}")
    log(f"  Initial : {score_badge(initial_score)}")
    log(f"  Final   : {score_badge(best_score)}")
    imp_col = GREEN if improvement >= MIN_IMPROVEMENT_TO_SAVE else DIM
    log(f"  Delta   : {imp_col}{improvement:+.1%}{RESET}")
    log(SEP)

    # Distill and save
    skill_saved = None
    if improvement >= MIN_IMPROVEMENT_TO_SAVE and best_score >= MIN_FINAL_SCORE_TO_SAVE:
        log(f"  {info('Distilling skill...')}")
        skill    = _distill_skill(
            problem, problem_type, history,
            best_response, initial_score, best_score,
        )
        skill    = _quality_gate(
            skill, problem, problem_type, history,
            best_response, initial_score, best_score,
        )
        skill_id, action = skill_store.upsert_skill(skill)
        skill["id"]  = skill_id
        skill_saved  = skill
        sname = skill["name"]
        log(f"  {success(f'Skill {action}: {CYAN}{sname}{RESET}')}")
    elif improvement < MIN_IMPROVEMENT_TO_SAVE:
        log(f"  {DIM}Improvement ({improvement:+.1%}) below threshold — no skill saved.{RESET}")
    else:
        log(f"  {DIM}Final score ({best_score:.1%}) too low — no skill saved.{RESET}")

    return {
        "best_answer":     best_response,
        "best_score":      best_score,
        "initial_score":   initial_score,
        "improvement":     improvement,
        "attempts":        len(history),
        "attempt_history": history,
        "skill_saved":     skill_saved,
        "skills_used":     [s["name"] for s in retrieved],
    }
