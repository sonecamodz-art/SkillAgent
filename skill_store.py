"""
Skill store — persists skills as JSON files, provides semantic search,
consolidation, deletion, and statistics.
"""
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from config import (
    SKILLS_DIR, TOP_K_SKILLS, SIMILARITY_THRESHOLD,
    CONSOLIDATION_THRESHOLD, QUERY_EXPANSION_ENABLED, QUERY_EXPANSION_COUNT,
)
import embedder


# ── Helpers ───────────────────────────────────────────────────────────────────

def _path(skill_id: str) -> Path:
    return SKILLS_DIR / f"{skill_id}.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _assign_id() -> str:
    return str(uuid.uuid4())[:8]


# ── CRUD ──────────────────────────────────────────────────────────────────────

def save_skill(skill: dict) -> str:
    if "id" not in skill or not skill["id"]:
        skill["id"] = _assign_id()
    if "created_at" not in skill:
        skill["created_at"] = _now()
    skill["updated_at"] = _now()

    _path(skill["id"]).write_text(
        json.dumps(skill, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    cache = embedder.load_cache()
    cache[skill["id"]] = embedder.embed(embedder.skill_search_text(skill))
    embedder.save_cache(cache)
    print(f"[SkillStore] Saved: '{skill['name']}' ({skill['id']})")
    return skill["id"]


def load_all() -> list:
    skills = []
    for f in SKILLS_DIR.glob("*.json"):
        try:
            skill = json.loads(f.read_text(encoding="utf-8"))
            if "id" not in skill or "name" not in skill:
                continue
            skills.append(skill)
        except (json.JSONDecodeError, OSError):
            pass
    return skills


def get(skill_id: str) -> Optional[dict]:
    p = _path(skill_id)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def forget(skill_id: str) -> bool:
    """Delete a skill by ID. Returns True if found and deleted."""
    p = _path(skill_id)
    if not p.exists():
        return False
    skill = json.loads(p.read_text(encoding="utf-8"))
    p.unlink()
    cache = embedder.load_cache()
    cache.pop(skill_id, None)
    embedder.save_cache(cache)
    print(f"[SkillStore] Deleted: '{skill.get('name', skill_id)}'")
    return True


def increment_use(skill_id: str) -> None:
    p = _path(skill_id)
    if not p.exists():
        return
    skill = json.loads(p.read_text(encoding="utf-8"))
    skill["use_count"]  = skill.get("use_count", 0) + 1
    skill["updated_at"] = _now()
    p.write_text(json.dumps(skill, indent=2, ensure_ascii=False), encoding="utf-8")


# ── Search ────────────────────────────────────────────────────────────────────

def _search_single(query: str, top_k: int = TOP_K_SKILLS) -> list:
    """Search by a single query string."""
    skills = load_all()
    if not skills:
        return []
    cache   = embedder.load_cache()
    query_v = embedder.embed(query)
    dirty   = False
    scored  = []
    for skill in skills:
        sid = skill["id"]
        vec = cache.get(sid)
        if vec is None:
            vec         = embedder.embed(embedder.skill_search_text(skill))
            cache[sid]  = vec
            dirty       = True
        sim = embedder.cosine_sim(query_v, vec)
        if sim >= SIMILARITY_THRESHOLD:
            scored.append((sim, skill))
    if dirty:
        embedder.save_cache(cache)
    scored.sort(key=lambda x: x[0], reverse=True)
    return [(sim, s) for sim, s in scored[:top_k]]


def _expand_query(query: str) -> list:
    """Generate multiple search angles to improve recall."""
    if not QUERY_EXPANSION_ENABLED:
        return [query]

    import re
    queries = [query]

    # Domain-augmented version
    math_hits = len(re.findall(
        r'\b(?:solve|integrate|derivative|calculate|equation|polynomial|matrix|'
        r'vector|limit|integral|algebra|calculus)\b|[=+\-*/^√∫∑]|\bx\^?\d|\d+x',
        query, re.I
    ))
    code_hits = len(re.findall(
        r'\b(?:function|def|class|algorithm|program|code|python|implement|'
        r'sort|search|data structure|recursion|loop|array)\b',
        query, re.I
    ))

    if math_hits >= code_hits and math_hits > 0:
        queries.append(query + " math algebra symbolic sympy notation")
        queries.append(query + " calculus formula expression computation")
    elif code_hits > 0:
        queries.append(query + " code python output format algorithm")
        queries.append(query + " programming implementation result")
    else:
        queries.append(query + " explanation concept strategy approach")

    return queries[:QUERY_EXPANSION_COUNT]


def search(query: str, top_k: int = TOP_K_SKILLS) -> list:
    """
    Semantic search with query expansion.
    Returns deduplicated list of skills, ranked by best similarity found.
    """
    queries  = _expand_query(query)
    best_sim: dict = {}   # skill_id -> (sim, skill)

    for q in queries:
        for sim, skill in _search_single(q, top_k):
            sid = skill["id"]
            if sid not in best_sim or sim > best_sim[sid][0]:
                best_sim[sid] = (sim, skill)

    ranked = sorted(best_sim.values(), key=lambda x: x[0], reverse=True)
    results = [skill for _, skill in ranked[:top_k]]

    if results:
        print(f"[SkillStore] Retrieved {len(results)} skill(s): {[s['name'] for s in results]}")
    return results


# ── Upsert ────────────────────────────────────────────────────────────────────

def upsert_skill(skill: dict) -> tuple:
    """
    Save a skill, but update an existing very-similar one only if new score is better.
    Returns (skill_id, action) where action is 'created', 'updated', or 'skipped'.
    """
    existing = load_all()
    if not existing:
        return save_skill(skill), "created"

    cache     = embedder.load_cache()
    query_vec = embedder.embed(embedder.skill_search_text(skill))
    best_sim  = 0.0
    best_match = None

    for s in existing:
        vec = cache.get(s["id"])
        if vec is None:
            vec = embedder.embed(embedder.skill_search_text(s))
            cache[s["id"]] = vec
        sim = embedder.cosine_sim(query_vec, vec)
        if sim > best_sim:
            best_sim   = sim
            best_match = s

    embedder.save_cache(cache)

    if best_match and best_sim >= CONSOLIDATION_THRESHOLD:
        old_final = best_match.get("score_history", {}).get("final", 0.0)
        new_final = skill.get("score_history", {}).get("final", 0.0)
        if new_final > old_final:
            skill["id"]         = best_match["id"]
            skill["created_at"] = best_match.get("created_at", _now())
            skill["use_count"]  = best_match.get("use_count", 0)
            print(f"[SkillStore] Updating '{best_match['name']}' ({old_final:.0%} → {new_final:.0%})")
            return save_skill(skill), "updated"
        else:
            print(f"[SkillStore] Existing '{best_match['name']}' already at {old_final:.0%} — not updating.")
            return best_match["id"], "skipped"

    return save_skill(skill), "created"


# ── Statistics ────────────────────────────────────────────────────────────────

def get_stats() -> dict:
    skills = load_all()
    if not skills:
        return {
            "total": 0, "by_domain": {}, "avg_improvement": 0,
            "perfect": 0, "most_used": None, "total_use": 0,
        }

    by_domain: dict = {}
    improvements    = []
    perfect         = 0
    most_used       = None
    max_use         = -1
    total_use       = 0

    for skill in skills:
        domain = skill.get("problem_type", "general")
        by_domain[domain] = by_domain.get(domain, 0) + 1

        hist = skill.get("score_history", {})
        imp  = hist.get("improvement", 0)
        fin  = hist.get("final", 0)
        improvements.append(imp)
        if fin >= 0.98:
            perfect += 1

        use = skill.get("use_count", 0)
        total_use += use
        if use > max_use:
            max_use  = use
            most_used = skill["name"]

    return {
        "total":           len(skills),
        "by_domain":       by_domain,
        "avg_improvement": sum(improvements) / len(improvements) if improvements else 0,
        "perfect":         perfect,
        "most_used":       most_used,
        "max_use":         max_use,
        "total_use":       total_use,
    }


# ── Consolidation helpers ─────────────────────────────────────────────────────

def find_similar_groups(threshold: float = None) -> list:
    """
    Find clusters of skills that are very similar to each other.
    Returns list of lists of skill_ids, only groups with 2+ members.
    """
    if threshold is None:
        threshold = CONSOLIDATION_THRESHOLD

    skills = load_all()
    if len(skills) < 2:
        return []

    cache = embedder.load_cache()
    vecs  = {}
    for s in skills:
        sid = s["id"]
        vec = cache.get(sid)
        if vec is None:
            vec        = embedder.embed(embedder.skill_search_text(s))
            cache[sid] = vec
        vecs[sid] = vec
    embedder.save_cache(cache)

    # Build adjacency (undirected)
    adj: dict = {s["id"]: set() for s in skills}
    ids  = [s["id"] for s in skills]
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            sim = embedder.cosine_sim(vecs[ids[i]], vecs[ids[j]])
            if sim >= threshold:
                adj[ids[i]].add(ids[j])
                adj[ids[j]].add(ids[i])

    # BFS to find connected components
    visited: set = set()
    groups: list = []
    for sid in ids:
        if sid in visited:
            continue
        group = []
        queue = [sid]
        while queue:
            cur = queue.pop(0)
            if cur in visited:
                continue
            visited.add(cur)
            group.append(cur)
            queue.extend(adj[cur] - visited)
        if len(group) >= 2:
            groups.append(group)

    return groups
