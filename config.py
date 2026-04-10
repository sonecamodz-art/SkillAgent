from pathlib import Path

BASE_DIR    = Path(__file__).parent
SKILLS_DIR  = BASE_DIR / "skills"
SKILLS_DIR.mkdir(exist_ok=True)

# ── Ollama ────────────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = "http://localhost:11434"
MODEL           = "qwen3.5:9b"

# ── Learning loop ─────────────────────────────────────────────────────────────
MAX_ATTEMPTS             = 5
MIN_IMPROVEMENT_TO_SAVE  = 0.08
MIN_FINAL_SCORE_TO_SAVE  = 0.45
EARLY_EXIT_SCORE         = 0.98

# ── Adaptive attempts — reduce retries when relevant skills already loaded ────
ADAPTIVE_ATTEMPTS = True   # reduce MAX_ATTEMPTS when skills cover the domain
MIN_ATTEMPTS      = 2      # never go below this

# ── Skill quality gate ────────────────────────────────────────────────────────
QUALITY_GATE_ENABLED    = True
MIN_SKILL_QUALITY_SCORE = 0.55   # 0-1; skills below this are re-distilled once

# ── Skill retrieval ───────────────────────────────────────────────────────────
TOP_K_SKILLS         = 4
SIMILARITY_THRESHOLD = 0.18

# ── Query expansion — search under multiple angles for better recall ──────────
QUERY_EXPANSION_ENABLED = True
QUERY_EXPANSION_COUNT   = 3

# ── Consolidation — merge skills with similarity above this threshold ─────────
CONSOLIDATION_THRESHOLD = 0.72

# ── Inference ─────────────────────────────────────────────────────────────────
CONTEXT_WINDOW  = 16384
ENABLE_THINKING = True

# ── Embeddings ────────────────────────────────────────────────────────────────
EMBED_MODEL = "all-MiniLM-L6-v2"

# ── Request timeout ───────────────────────────────────────────────────────────
REQUEST_TIMEOUT = 600
