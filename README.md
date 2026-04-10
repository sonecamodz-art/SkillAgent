# Skill Agent

A local self-improving AI agent powered by **qwen3.5:9b** via Ollama.

The agent attempts problems, scores its own answers, retries with feedback, and distills what it learned into reusable **skill files**. Future queries on similar problems automatically retrieve and apply the relevant skills.

---

## How it works

```
Problem given
    │
    ▼
Search skill store ──► Inject relevant skills into system prompt
    │
    ▼
Attempt 1 ──► Score ──► If good enough: done
    │                          │
    │               If not: feed score + feedback back
    ▼
Attempt 2 ──► Score ──► ...up to MAX_ATTEMPTS
    │
    ▼
Did it improve ≥8% AND reach ≥45%?
    │
    ├── Yes: Distill generalizable skill ──► Save to skills/
    └── No:  Log reason, move on

Next time a similar problem arrives:
    ► Semantic search finds the skill
    ► Injects the strategy into context
    ► Model starts from a better baseline
```

---

## Setup

**Prerequisites:** Python 3.10+, Ollama running with `qwen3.5:9b` pulled.

```bash
# 1. Pull the model
ollama pull qwen3.5:9b

# 2. Install (registers the 'sa' CLI command)
pip install -e .

# 3. Verify everything works
sa demo
```

On first run, `sentence-transformers` downloads `all-MiniLM-L6-v2` (~90 MB).
Falls back to keyword-based search if offline.

**Dependencies** (from `setup.py`): `requests`, `sentence-transformers`, `numpy`, `sympy`

---

## Commands

### `learn` — teach the agent

```bash
sa learn exercises/math/chain_rule.txt   # from a file
sa learn                                  # interactive mode
```

Pass a `.txt` exercise file or omit for interactive input. The agent attempts the problem, scores itself, retries with feedback, and saves what it learned.

**Exercise file format:**
```
type: math
problem: Solve 2x² - 7x + 3 = 0
expected: 3, 0.5
```
Types: `math`, `code`, `general`. Multi-line values are supported with indented continuation lines.

### `query` — use accumulated skills

```bash
sa query "What is the integral of x*sin(x) dx?"   # inline
sa query                                            # interactive chat
```

Relevant skills are retrieved automatically before each response. Type `exit` to quit interactive mode.

### `skills` — inspect the library

```bash
sa skills
```

Lists all learned skills sorted by final score, with color-coded scores, improvement bars, tags, and usage stats.

### `stats` — library statistics

```bash
sa stats
```

Aggregate stats: total skills, breakdown by domain, average improvement, most-used skill, total uses.

### `masslearn` — bulk learn from a folder

```bash
sa masslearn exercises/
sa masslearn exercises/math/
```

Runs the learning loop on every `.txt` file in a folder (recursive). Shows a live progress bar and full summary at the end.

### `test` — regression test

```bash
sa test exercises/
sa test exercises/math/
```

Scores attempt 1 only — no retries, no skill saving. Shows which problems the model can now solve correctly on the first try with current skills loaded.

### `consolidate` — merge duplicate skills

```bash
sa consolidate
```

Finds groups of very similar skills (above `CONSOLIDATION_THRESHOLD`) and merges each group into one comprehensive skill. Useful after a large `masslearn` run.

### `forget` — delete a skill

```bash
sa forget a1b2c3d4
```

Permanently deletes a skill by its 8-character ID. View IDs with `sa skills`. Prompts for confirmation.

### `demo` — sanity check

```bash
sa demo
```

Runs a quadratic equation and a FizzBuzz problem end-to-end to verify Ollama is running and scoring works.

---

## Tuning

All constants are in `config.py`:

| Setting | Default | Effect |
|---|---|---|
| `MAX_ATTEMPTS` | `5` | Max retries per problem |
| `MIN_ATTEMPTS` | `2` | Never go below this (with adaptive attempts on) |
| `EARLY_EXIT_SCORE` | `0.98` | Stop retrying early if this score is reached |
| `MIN_IMPROVEMENT_TO_SAVE` | `0.08` | Min score delta to bother saving a skill |
| `MIN_FINAL_SCORE_TO_SAVE` | `0.45` | Min quality threshold for saving a skill |
| `ADAPTIVE_ATTEMPTS` | `True` | Reduce retries when relevant skills already cover the domain |
| `QUALITY_GATE_ENABLED` | `True` | Re-distill skills that fall below `MIN_SKILL_QUALITY_SCORE` |
| `MIN_SKILL_QUALITY_SCORE` | `0.55` | Skills below this are re-distilled once |
| `TOP_K_SKILLS` | `4` | Max skills injected per query |
| `SIMILARITY_THRESHOLD` | `0.18` | Cosine similarity floor for skill retrieval |
| `CONSOLIDATION_THRESHOLD` | `0.72` | Similarity above which skills are merged by `consolidate` |
| `QUERY_EXPANSION_ENABLED` | `True` | Search under multiple angles for better recall |
| `QUERY_EXPANSION_COUNT` | `3` | Number of expanded queries |
| `CONTEXT_WINDOW` | `16384` | Ollama `num_ctx` (tokens) |
| `ENABLE_THINKING` | `True` | qwen3.5:9b thinking mode |
| `REQUEST_TIMEOUT` | `600` | Ollama request timeout in seconds |

---

## File layout

```
skill_agent/
├── config.py          All tunable constants
├── ollama_client.py   Thin Ollama REST wrapper
├── embedder.py        Sentence-transformers embeddings + TF-IDF fallback
├── skill_store.py     Skill persistence and semantic search
├── scorer.py          Math (sympy), Code (subprocess), General (LLM-judge)
├── learner.py         Core attempt → score → retry → distill loop
├── agent.py           Single-pass query with skill retrieval
├── _unit_helper.py    Internal scoring utilities
├── colors.py          Terminal color/badge helpers
├── main.py            CLI entry point (sa command)
├── setup.py           Package install + sa entrypoint registration
├── requirements.txt
├── exercises/         Bundled .txt exercise files
│   ├── math/
│   ├── code/
│   └── general/
└── skills/            Auto-created. Stores skill JSON files + embed cache.
```

---

## Skill file format

Each learned skill is a JSON file in `skills/`:

```json
{
  "id":             "a1b2c3d4",
  "name":           "solve_quadratic_via_formula",
  "description":    "Solves quadratic equations ax²+bx+c=0 using the quadratic formula.",
  "tags":           ["math", "algebra", "quadratic", "roots"],
  "problem_type":   "math",
  "strategy":       "1. Identify a, b, c...\n2. Compute discriminant...\n3. Apply formula...",
  "key_insight":    "Always check discriminant sign before computing roots.",
  "common_mistakes":"Forgetting to consider both ± cases gives only one root.",
  "score_history":  { "initial": 0.30, "final": 0.97, "improvement": 0.67 },
  "use_count":      3,
  "created_at":     "2026-04-10T14:23:00+00:00",
  "updated_at":     "2026-04-10T15:01:00+00:00"
}
```