"""
Local embedding engine using sentence-transformers.

All embeddings are cached to skills/.embed_cache.json so the model only
needs to re-encode when new skills are added or tags change.
"""
import json
import re
import numpy as np
from pathlib import Path
from config import SKILLS_DIR, EMBED_MODEL

CACHE_FILE = SKILLS_DIR / ".embed_cache.json"

_model      = None   # lazy-loaded on first use
_use_tfidf  = False  # fallback flag


def _get_model():
    global _model, _use_tfidf
    if _model is not None or _use_tfidf:
        return _model
    try:
        from sentence_transformers import SentenceTransformer
        print(f"[Embedder] Loading {EMBED_MODEL} (first-run download if needed)...")
        _model = SentenceTransformer(EMBED_MODEL)
        print("[Embedder] Model ready.")
    except Exception as e:
        print(f"[Embedder] Could not load sentence-transformers ({e}).")
        print("[Embedder] Falling back to keyword-based TF-IDF similarity.")
        _use_tfidf = True
    return _model


def _tfidf_embed(text: str, dim: int = 384) -> list[float]:
    """
    Deterministic keyword-hashing fallback when sentence-transformers
    is unavailable (e.g. no internet on first run).
    Quality is lower than real embeddings but cosine search still works.
    """
    import hashlib
    words  = re.sub(r'[^a-z0-9 ]', ' ', text.lower()).split()
    vec    = np.zeros(dim)
    for word in words:
        h   = int(hashlib.md5(word.encode()).hexdigest(), 16)
        idx = h % dim
        vec[idx] += 1.0
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec /= norm
    return vec.tolist()


def embed(text: str) -> list[float]:
    """Return a normalised embedding vector for text."""
    _get_model()
    if _use_tfidf:
        return _tfidf_embed(text)
    vec = _model.encode(text, normalize_embeddings=True)
    return vec.tolist()


def cosine_sim(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two already-normalised vectors."""
    return float(np.dot(np.array(a), np.array(b)))


def load_cache() -> dict:
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_cache(cache: dict) -> None:
    CACHE_FILE.write_text(
        json.dumps(cache, separators=(",", ":")),
        encoding="utf-8",
    )


def skill_search_text(skill: dict) -> str:
    """Canonical text used to embed a skill for retrieval."""
    parts = [
        skill.get("name", ""),
        skill.get("description", ""),
        " ".join(skill.get("tags", [])),
        skill.get("problem_type", ""),
    ]
    return " ".join(p for p in parts if p)
