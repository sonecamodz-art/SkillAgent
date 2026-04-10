# Skill Agent

A local self-improving AI agent powered by **qwen3.5:9b** via Ollama.

The agent attempts problems, scores its own answers, retries with feedback,
and distills what it learned into reusable **skill files**. Future queries on
similar problems automatically retrieve and apply the relevant skills.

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

**Prerequisites:** Python 3.10+, Ollama running with qwen3.5:9b pulled.

```bash
# 1. Pull the model if you haven't
ollama pull qwen3.5:9b

# 2. Install dependencies
pip install -r requirements.txt

# 3. Verify everything works
python main.py demo
```

On first run, `sentence-transformers` downloads `all-MiniLM-L6-v2` (~90 MB).
If you're offline, the system automatically falls back to keyword-based search.

---

## Commands

### Learn — teach the agent something
```bash
python main.py learn
```
Interactive prompt. You provide a problem, an expected answer, and the
problem type (`math`, `code`, or `general`). The agent works through it
and saves what it learned.

### Query — use accumulated skills
```bash
python main.py query
```
Conversational mode. Relevant skills are retrieved automatically before
each response. Type `exit` to quit.

### Skills — inspect the library
```bash
python main.py skills
```
Lists all learned skills with their score improvement and use count.

### Batch — learn from a file
```bash
python main.py batch --file problems.json
```
Runs the learning loop on every problem in a JSON file. Great for
building up the skill library quickly.

**problems.json format:**
```json
[
  {
    "problem":      "Solve 2x² - 7x + 3 = 0",
    "expected":     "3, 0.5",
    "problem_type": "math"
  },
  {
    "problem":      "Write Python code that prints the first 10 Fibonacci numbers",
    "expected":     "0\n1\n1\n2\n3\n5\n8\n13\n21\n34",
    "problem_type": "code"
  },
  {
    "problem":      "Explain the difference between a mutex and a semaphore",
    "expected":     "A good answer covers: mutual exclusion, counting semaphores, ownership",
    "problem_type": "general"
  }
]
```

### Demo — quick sanity check
```bash
python main.py demo
```
Runs a math problem and a FizzBuzz code problem end-to-end.

---

## Tuning

All constants are in `config.py`:

| Setting | Default | Effect |
|---|---|---|
| `MAX_ATTEMPTS` | 5 | How many retries per problem |
| `MIN_IMPROVEMENT_TO_SAVE` | 0.08 | Min delta to bother saving a skill |
| `MIN_FINAL_SCORE_TO_SAVE` | 0.45 | Min quality for a skill worth saving |
| `TOP_K_SKILLS` | 4 | Max skills injected per query |
| `SIMILARITY_THRESHOLD` | 0.25 | Cosine sim floor for retrieval |
| `CONTEXT_WINDOW` | 16384 | Ollama num_ctx (tokens) |
| `ENABLE_THINKING` | True | qwen3.5:9b thinking mode |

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
├── main.py            CLI entry point
├── requirements.txt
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
