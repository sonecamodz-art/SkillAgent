"""
Query agent — answers questions using retrieved skills as context.
Uses query expansion for better skill recall.
"""
from ollama_client import chat
import skill_store
from colors import score_color, CYAN, RESET, DIM, GREEN, YELLOW


def query(question: str, verbose: bool = True) -> str:
    """
    Answer a question using retrieved skills as context.
    Query expansion generates multiple search angles to surface
    relevant skills that a single query might miss.
    """
    retrieved = skill_store.search(question)

    system = (
        "You are a knowledgeable assistant backed by a library of learned strategies.\n"
        "Apply the provided skills where relevant.\n"
        "Think carefully before answering.\n"
        "For math problems: always present your final answer in \\boxed{} notation "
        "using plain Python/SymPy syntax (log not ln, exp(x) not e^x, explicit * everywhere).\n"
        "For code problems: wrap solutions in ```python``` blocks and print ONLY the required output.\n"
    )

    if retrieved:
        system += "\n=== LEARNED SKILLS ===\n"
        for skill in retrieved:
            system += (
                f"\n[{skill['name']}]\n"
                f"Applies to: {', '.join(skill.get('tags', []))}\n"
                f"Strategy:\n{skill['strategy']}\n"
            )
            if skill.get("key_insight"):
                system += f"Key insight: {skill['key_insight']}\n"
            skill_store.increment_use(skill["id"])
        system += "\n======================\n"

        if verbose:
            names = [f"{CYAN}{s['name']}{RESET}" for s in retrieved]
            print(f"[Agent] Skills loaded: {', '.join(names)}")
    else:
        if verbose:
            print(f"{DIM}[Agent] No relevant skills found — using base knowledge.{RESET}")

    _, response = chat(
        [{"role": "user", "content": question}],
        system=system,
        thinking=True,
    )

    return response
