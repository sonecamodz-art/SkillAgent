"""
sa — Skill Agent CLI

A local self-improving AI that learns from exercises, saves reusable
skills, and applies them automatically to future queries.
"""
import sys
import os
import warnings
warnings.filterwarnings("ignore")   # suppress urllib3 version warning

# Ensure the skill_agent folder is always on sys.path regardless of where
# the 'sa' command is invoked from.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from pathlib import Path
import colors as C


# ── Exercise file parser ──────────────────────────────────────────────────────

def parse_exercise(path: str) -> dict:
    """
    Parse a plain-text exercise file into {type, problem, expected}.

    Format:
        type: math
        problem: Solve 2x^2 - 7x + 3 = 0
        expected: 3, 0.5

    Multi-line values — indent continuation lines:
        problem:
            Write a Python program that...
        expected:
            line 1
            line 2
    """
    text    = Path(path).read_text(encoding="utf-8")
    fields  = {"type": "", "problem": "", "expected": ""}
    current = None

    for line in text.splitlines():
        lower = line.strip().lower()
        if lower.startswith("type:"):
            current = "type"
            fields["type"] = line.split(":", 1)[1].strip().lower()
        elif lower.startswith("problem:"):
            current = "problem"
            rest = line.split(":", 1)[1].strip()
            if rest:
                fields["problem"] = rest
        elif lower.startswith("expected:"):
            current = "expected"
            rest = line.split(":", 1)[1].strip()
            if rest:
                fields["expected"] = rest
        elif current:
            stripped = line.strip()
            if stripped:
                sep = "\n" if fields[current] else ""
                fields[current] += sep + stripped

    if not fields["problem"]:
        raise ValueError("Exercise file must contain a 'problem:' field.")
    if not fields["expected"]:
        raise ValueError("Exercise file must contain an 'expected:' field.")
    if fields["type"] not in ("math", "code", "general"):
        print(C.warn(f"Unknown type '{fields['type']}' — defaulting to 'general'."))
        fields["type"] = "general"

    return fields


# ── Shared result printer ─────────────────────────────────────────────────────

def _print_result(report: dict) -> None:
    bs = report["best_score"]
    imp = report["improvement"]
    imp_col = C.GREEN if imp >= 0.08 else C.DIM

    print(f"\n{C.CYAN}{'═' * 52}{C.RESET}")
    print(f"  {C.BRIGHT}RESULT{C.RESET}")
    print(f"{C.CYAN}{'═' * 52}{C.RESET}")
    print(f"  Best score    {C.DIM}:{C.RESET} {C.score_badge(bs)}")
    print(f"  Initial score {C.DIM}:{C.RESET} {C.score_badge(report['initial_score'])}")
    print(f"  Improvement   {C.DIM}:{C.RESET} {imp_col}{imp:+.1%}{C.RESET}")
    print(f"  Attempts used {C.DIM}:{C.RESET} {report['attempts']}")
    if report["skills_used"]:
        print(f"  Skills used   {C.DIM}:{C.RESET} {C.DIM}{', '.join(report['skills_used'])}{C.RESET}")
    if report["skill_saved"]:
        sk = report["skill_saved"]
        print(f"  Skill saved   {C.DIM}:{C.RESET} {C.CYAN}{sk['name']}{C.RESET}")
    print(f"\n{C.BRIGHT}Best answer:{C.RESET}\n{report['best_answer']}")


# ── learn ─────────────────────────────────────────────────────────────────────

def cmd_learn(args):
    """
    learn [file.txt]

    Run a learning session. The agent attempts the problem, scores itself,
    retries with escalating feedback, and saves what it learned as a
    reusable skill if improvement is meaningful.

    If no file is given, opens interactive mode where you type the problem,
    expected answer, and problem type manually.

    Examples:
      sa learn exercises/math/chain_rule.txt
      sa learn
    """
    from learner import learn

    if args.file:
        try:
            ex = parse_exercise(args.file)
        except (FileNotFoundError, ValueError) as e:
            print(C.error(str(e)))
            sys.exit(1)

        print(f"\n{C.BRIGHT}[Learn]{C.RESET} {C.CYAN}{args.file}{C.RESET}")
        print(f"  {C.DIM}Type   :{C.RESET} {C.domain_badge(ex['type'])} {ex['type']}")
        print(f"  {C.DIM}Problem:{C.RESET} {ex['problem'][:80]}{'…' if len(ex['problem']) > 80 else ''}")
        print(f"  {C.DIM}Expect :{C.RESET} {ex['expected'][:60]}{'…' if len(ex['expected']) > 60 else ''}\n")
        report = learn(ex["problem"], ex["expected"], ex["type"], verbose=True)

    else:
        print(C.header("SKILL AGENT  —  LEARN MODE"))
        print(f"\n{C.DIM}Type a problem, give the expected answer, and watch the agent learn.{C.RESET}\n")

        problem_type = input(f"{C.CYAN}Problem type{C.RESET} [math / code / general]: ").strip().lower()
        if problem_type not in ("math", "code", "general"):
            print(C.warn(f"Unknown type — defaulting to 'general'."))
            problem_type = "general"

        print(f"\n{C.BRIGHT}Problem{C.RESET} (blank line to finish):")
        lines = []
        while True:
            line = input()
            if not line and lines:
                break
            lines.append(line)
        problem = "\n".join(lines).strip()
        if not problem:
            print(C.warn("No problem entered."))
            return

        if problem_type == "math":
            expected = input(f"\n{C.BRIGHT}Expected answer{C.RESET} (e.g. '42', '3, -1', 'x**2 + 1'): ").strip()
        elif problem_type == "code":
            expected = input(f"\n{C.BRIGHT}Expected stdout{C.RESET}: ").strip()
        else:
            print(f"\n{C.BRIGHT}Grading criteria{C.RESET} — what does a correct answer look like?")
            expected = input("> ").strip()

        report = learn(problem, expected, problem_type, verbose=True)

    _print_result(report)


# ── query ─────────────────────────────────────────────────────────────────────

def cmd_query(args):
    """
    query [question...]

    Ask anything. The agent searches your skill library for relevant
    strategies, injects them as context, then answers with thinking enabled.
    The more skills you have, the better the answers.

    Inline question goes straight to answer. Omit for interactive chat.

    Examples:
      sa query "What is the integral of x*sin(x) dx?"
      sa query How does Python handle memory management?
      sa query
    """
    from agent import query

    inline = " ".join(args.question).strip() if args.question else ""
    if inline:
        answer = query(inline, verbose=True)
        print(f"\n{C.BRIGHT}Agent:{C.RESET}\n{answer}")
        return

    print(C.header("SKILL AGENT  —  QUERY MODE"))
    print(f"\n{C.DIM}Relevant skills load automatically. Type 'exit' to quit.{C.RESET}\n")

    while True:
        try:
            question = input(f"{C.CYAN}You:{C.RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{C.DIM}Bye.{C.RESET}")
            break
        if question.lower() in ("exit", "quit", "q", ""):
            break
        answer = query(question, verbose=True)
        print(f"\n{C.BRIGHT}Agent:{C.RESET}\n{answer}\n{C.DIM}{'─' * 60}{C.RESET}\n")


# ── skills ────────────────────────────────────────────────────────────────────

def cmd_skills(_args):
    """
    skills

    Display your full skill library sorted by final score, with color-coded
    scores, improvement bars, tags, and usage stats.

    Example:
      sa skills
    """
    import skill_store

    skills = skill_store.load_all()
    if not skills:
        print(f"\n{C.YELLOW}No skills learned yet.{C.RESET}")
        print(f"Run: {C.CYAN}sa learn exercises/math/chain_rule.txt{C.RESET}")
        return

    skills_sorted = sorted(
        skills,
        key=lambda s: s.get("score_history", {}).get("final", 0),
        reverse=True,
    )

    print(f"\n{C.CYAN}╔{'═' * 54}╗")
    title = f"  SKILL LIBRARY  {len(skills)} skill{'s' if len(skills) != 1 else ''}"
    print(f"║{title:<54}║")
    print(f"╚{'═' * 54}╝{C.RESET}\n")

    for skill in skills_sorted:
        hist    = skill.get("score_history", {})
        imp     = hist.get("improvement", 0)
        initial = hist.get("initial", 0)
        final   = hist.get("final", 0)
        pt      = skill.get("problem_type", "general")

        print(f"  {C.domain_badge(pt)} {C.BRIGHT}{skill['name']}{C.RESET}  {C.DIM}[{skill['id']}]{C.RESET}")
        print(f"     {C.DIM}{skill.get('description', '')[:65]}{C.RESET}")
        print(f"     Tags  : {C.DIM}{', '.join(skill.get('tags', []))}{C.RESET}")
        if hist:
            print(f"     Score : {C.score_badge(initial)} → {C.score_badge(final)}  "
                  f"{C.bar(imp, 18)}  {C.score_color(imp)}{imp:+.0%}{C.RESET}")
        print(f"     Used  : {skill.get('use_count', 0)}×\n")


# ── stats ─────────────────────────────────────────────────────────────────────

def cmd_stats(_args):
    """
    stats

    Show aggregate statistics about your skill library: total skills,
    breakdown by domain, average improvement, most-used skill, and more.

    Example:
      sa stats
    """
    import skill_store

    st = skill_store.get_stats()
    if st["total"] == 0:
        print(f"\n{C.YELLOW}No skills yet. Run some exercises first.{C.RESET}")
        return

    print(C.header("SKILL AGENT  —  STATS"))
    print()

    print(f"  {C.BRIGHT}Total skills    {C.RESET}: {C.CYAN}{st['total']}{C.RESET}")

    dom = st["by_domain"]
    dom_str = "  ".join(
        f"{C.domain_badge(d)} {C.domain_color(d)}{n}{C.RESET}"
        for d, n in sorted(dom.items())
    )
    print(f"  {C.BRIGHT}By domain       {C.RESET}: {dom_str}")

    avg = st["avg_improvement"]
    print(f"  {C.BRIGHT}Avg improvement {C.RESET}: {C.score_color(avg)}{avg:+.1%}{C.RESET}  "
          f"{C.bar(avg, 20)}")

    perf_pct = st["perfect"] / st["total"] if st["total"] else 0
    print(f"  {C.BRIGHT}Perfect skills  {C.RESET}: {C.score_badge(perf_pct)} "
          f"({st['perfect']}/{st['total']})")

    if st["most_used"]:
        print(f"  {C.BRIGHT}Most used       {C.RESET}: {C.CYAN}{st['most_used']}{C.RESET} "
              f"({st['max_use']}×)")
    print(f"  {C.BRIGHT}Total uses      {C.RESET}: {st['total_use']}×")
    print()


# ── masslearn ─────────────────────────────────────────────────────────────────

def cmd_masslearn(args):
    """
    masslearn <folder>

    Run the learning loop on every .txt exercise file in a folder
    (searches subfolders too). Skills are saved or updated automatically.
    Shows a live progress bar and a full summary at the end.

    Examples:
      sa masslearn exercises/
      sa masslearn exercises/math/
    """
    from learner import learn

    folder = Path(args.folder)
    if not folder.exists() or not folder.is_dir():
        print(C.error(f"'{args.folder}' is not a valid folder."))
        sys.exit(1)

    files = sorted(f for f in folder.rglob("*.txt") if not f.name.startswith("."))
    if not files:
        print(C.warn(f"No .txt exercise files found in: {folder}"))
        return

    print(f"\n{C.CYAN}╔{'═' * 54}╗")
    title = f"  MASS LEARN  {len(files)} file(s)  in  {folder}"
    print(f"║{title:<54}║")
    print(f"╚{'═' * 54}╝{C.RESET}\n")

    results = []
    for i, filepath in enumerate(files, 1):
        prog = C.progress_bar(i - 1, len(files))
        print(f"{C.CYAN}{'━' * 60}{C.RESET}")
        print(f"  {prog}  {C.BRIGHT}{filepath.relative_to(folder)}{C.RESET}")
        print(f"{C.CYAN}{'━' * 60}{C.RESET}")

        try:
            ex = parse_exercise(str(filepath))
        except Exception as e:
            print(C.error(f"Skipped (parse error): {e}"))
            results.append({"file": filepath.name, "status": "parse_error", "error": str(e)})
            print()
            continue

        try:
            report = learn(ex["problem"], ex["expected"], ex["type"], verbose=True)
            results.append({
                "file":        filepath.name,
                "status":      "ok",
                "score":       report["best_score"],
                "improvement": report["improvement"],
                "attempts":    report["attempts"],
                "skill":       report["skill_saved"]["name"] if report["skill_saved"] else None,
            })
        except KeyboardInterrupt:
            print(f"\n{C.YELLOW}Interrupted — stopping.{C.RESET}")
            break
        except Exception as e:
            print(C.error(f"Error: {e}"))
            results.append({"file": filepath.name, "status": "error", "error": str(e)})
        print()

    # ── Summary ───────────────────────────────────────────────────────────────
    ok         = [r for r in results if r["status"] == "ok"]
    failed     = [r for r in results if r["status"] in ("error", "parse_error")]
    skills_new = [r for r in ok if r["skill"]]
    perfect    = [r for r in ok if r["score"] >= 0.98]
    avg_score  = sum(r["score"] for r in ok) / len(ok) if ok else 0

    print(f"\n{C.CYAN}{'═' * 60}{C.RESET}")
    print(f"  {C.BRIGHT}MASS LEARN COMPLETE{C.RESET}")
    print(f"{C.CYAN}{'═' * 60}{C.RESET}")
    print(f"  Files processed : {C.CYAN}{len(ok)}{C.RESET} / {len(results)}")
    print(f"  Average score   : {C.score_badge(avg_score)}")
    print(f"  Perfect (≥98%)  : {C.GREEN}{len(perfect)}{C.RESET}")
    print(f"  Skills learned  : {C.CYAN}{len(skills_new)}{C.RESET}")
    if failed:
        print(f"  {C.RED}Errors          : {len(failed)}{C.RESET}")
        for r in failed:
            rfile = r["file"]; rerr = r.get("error", "unknown")
            print(f"    {C.error(f'{rfile}: {rerr}')}")
    if skills_new:
        print(f"\n  {C.BRIGHT}New / updated skills:{C.RESET}")
        for r in skills_new:
            print(f"    {C.success(C.CYAN + r['skill'] + C.RESET)}")
            print(f"      Score {C.score_badge(r['score'])}  "
                  f"({r['improvement']:+.0%})  "
                  f"in {r['attempts']} attempt{'s' if r['attempts'] != 1 else ''}")
    print()


# ── test ─────────────────────────────────────────────────────────────────────

def cmd_test(args):
    """
    test <folder>

    Regression test — run every exercise with current skills loaded but
    score attempt 1 ONLY (no learning, no retries, no skill saving).
    Shows which problems the model can now handle correctly on the first try.

    Examples:
      sa test exercises/
      sa test exercises/math/
    """
    import scorer as sc

    folder = Path(args.folder)
    if not folder.exists() or not folder.is_dir():
        print(C.error(f"'{args.folder}' is not a valid folder."))
        sys.exit(1)

    files = sorted(f for f in folder.rglob("*.txt") if not f.name.startswith("."))
    if not files:
        print(C.warn("No .txt exercise files found."))
        return

    # Import what we need
    import skill_store
    from ollama_client import chat

    def _system_with_skills(problem_type: str, problem: str) -> str:
        retrieved = skill_store.search(f"{problem_type} {problem}")
        sys_p = (
            "You are an expert problem-solver.\n"
            "For MATH: put final answer in \\boxed{} with plain Python/SymPy syntax.\n"
            "For CODE: wrap in ```python``` fences and print ONLY the required output.\n"
        )
        if retrieved:
            sys_p += "\n=== LEARNED SKILLS ===\n"
            for skill in retrieved:
                sys_p += f"\n[{skill['name']}]\n{skill['strategy']}\n"
                if skill.get("key_insight"):
                    sys_p += f"Key insight: {skill['key_insight']}\n"
        return sys_p

    print(f"\n{C.CYAN}╔{'═' * 54}╗")
    title = f"  REGRESSION TEST  {len(files)} exercises"
    print(f"║{title:<54}║")
    print(f"╚{'═' * 54}╝{C.RESET}\n")

    results = []
    for filepath in files:
        try:
            ex = parse_exercise(str(filepath))
        except Exception as e:
            results.append({"file": filepath.name, "passed": False, "score": 0, "error": str(e)})
            print(f"  {C.error(filepath.name + ' — parse error')}")
            continue

        sys_prompt = _system_with_skills(ex["type"], ex["problem"])
        _, response = chat(
            [{"role": "user", "content": ex["problem"]}],
            system=sys_prompt,
            thinking=True,
        )
        score_val, feedback = sc.score(ex["type"], ex["problem"], response, ex["expected"])
        passed = score_val >= 0.90

        badge = C.score_badge(score_val)
        icon  = C.success("") if passed else C.error("")
        fname = filepath.relative_to(folder)
        print(f"  {icon} {badge}  {fname}  {C.DIM}{feedback[:55]}{C.RESET}")
        results.append({
            "file":    str(fname),
            "passed":  passed,
            "score":   score_val,
            "feedback": feedback,
        })

    passed_list = [r for r in results if r["passed"]]
    failed_list = [r for r in results if not r["passed"]]
    pass_rate   = len(passed_list) / len(results) if results else 0

    print(f"\n{C.CYAN}{'═' * 60}{C.RESET}")
    print(f"  {C.score_badge(pass_rate)} passed on first attempt  "
          f"({len(passed_list)}/{len(results)})")
    if failed_list:
        print(f"\n  {C.YELLOW}Needs more learning:{C.RESET}")
        for r in failed_list:
            print(f"    {C.error(r['file'])}  {C.score_badge(r['score'])}")
        print(f"\n  Run: {C.CYAN}sa masslearn {args.folder}{C.RESET}")
    print()


# ── forget ────────────────────────────────────────────────────────────────────

def cmd_forget(args):
    """
    forget <skill_id>

    Permanently delete a skill from the library by its 8-character ID.
    View IDs with 'sa skills'. This cannot be undone.

    Example:
      sa forget a1b2c3d4
    """
    import skill_store

    skill = skill_store.get(args.skill_id)
    if not skill:
        print(C.error(f"No skill found with ID '{args.skill_id}'"))
        print(f"Run {C.CYAN}sa skills{C.RESET} to see all skill IDs.")
        sys.exit(1)

    print(f"\n  {C.YELLOW}About to delete:{C.RESET}")
    print(f"  {C.domain_badge(skill.get('problem_type', 'general'))} "
          f"{C.BRIGHT}{skill['name']}{C.RESET}  [{skill['id']}]")
    print(f"  {C.DIM}{skill.get('description', '')}{C.RESET}")

    confirm = input(f"\n  {C.RED}Delete this skill? [y/N]{C.RESET} ").strip().lower()
    if confirm != 'y':
        print(C.warn("Cancelled."))
        return

    skill_store.forget(args.skill_id)
    print(C.success(f"Skill '{skill['name']}' deleted."))


# ── consolidate ───────────────────────────────────────────────────────────────

def cmd_consolidate(_args):
    """
    consolidate

    Find groups of very similar skills and merge each group into one
    comprehensive skill that captures all their insights. Removes the
    duplicates and replaces them with a single stronger skill.

    This is useful after a large masslearn run where the model may have
    saved multiple skills that all say roughly the same thing.

    Example:
      sa consolidate
    """
    import skill_store
    from ollama_client import chat_simple
    import json, re

    groups = skill_store.find_similar_groups()

    if not groups:
        print(f"\n{C.success('No similar skill groups found — library looks clean.')}")
        return

    total_merged = 0
    total_deleted = 0

    print(f"\n{C.CYAN}╔{'═' * 54}╗")
    title = f"  CONSOLIDATE  {len(groups)} group(s) to merge"
    print(f"║{title:<54}║")
    print(f"╚{'═' * 54}╝{C.RESET}\n")

    for group_ids in groups:
        group_skills = [s for sid in group_ids if (s := skill_store.get(sid))]
        if len(group_skills) < 2:
            continue

        print(f"  {C.YELLOW}Group to merge:{C.RESET}")
        for s in group_skills:
            print(f"    {C.domain_badge(s.get('problem_type','general'))} {s['name']}  [{s['id']}]")

        # Build merge prompt
        skills_text = "\n\n".join(
            f"SKILL {i+1}: {s['name']}\n"
            f"Description: {s.get('description','')}\n"
            f"Strategy:\n{s.get('strategy','')}\n"
            f"Key insight: {s.get('key_insight','')}\n"
            f"Common mistakes: {s.get('common_mistakes','')}"
            for i, s in enumerate(group_skills)
        )

        best_final = max(
            s.get("score_history", {}).get("final", 0) for s in group_skills
        )
        pt = group_skills[0].get("problem_type", "general")

        prompt = f"""You are merging {len(group_skills)} related skills into one comprehensive skill.

{skills_text}

These skills address similar problems. Create ONE unified skill that:
1. Captures all unique, non-redundant insights from every skill
2. Has a clear numbered strategy
3. Is more useful than any individual skill alone

Output ONLY valid JSON, no preamble:
{{
  "name": "snake_case_descriptive_name",
  "description": "One sentence describing what problems this handles.",
  "tags": ["tag1", "tag2", "tag3", "tag4"],
  "problem_type": "{pt}",
  "strategy": "Numbered steps. Be specific and actionable.",
  "key_insight": "The most important combined insight.",
  "common_mistakes": "Combined list of what to avoid."
}}"""

        print(f"  {C.DIM}Merging...{C.RESET}", end="", flush=True)
        raw = chat_simple(prompt, system="Output only valid JSON.", thinking=False)
        print(f"\r  {C.DIM}           {C.RESET}\r", end="")

        try:
            raw_clean = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip())
            m = re.search(r'\{.*\}', raw_clean, re.DOTALL)
            merged = json.loads(m.group())

            # Combine score history
            all_initials = [s.get("score_history", {}).get("initial", 0) for s in group_skills]
            merged["score_history"] = {
                "initial":     round(min(all_initials), 3),
                "final":       round(best_final, 3),
                "improvement": round(best_final - min(all_initials), 3),
            }
            merged["use_count"] = sum(s.get("use_count", 0) for s in group_skills)

            # Delete old skills
            for s in group_skills:
                skill_store.forget(s["id"])
                total_deleted += 1

            # Save merged
            merged_id = skill_store.save_skill(merged)
            total_merged += 1
            mname = merged["name"]
            print(f"  {C.success(f'Merged → {C.CYAN}{mname}{C.RESET}  [{merged_id}]')}")

        except Exception as e:
            print(f"  {C.warn(f'Merge failed ({e}) — skills kept as-is.')}")

        print()

    print(f"{C.CYAN}{'═' * 60}{C.RESET}")
    print(f"  Merged {C.CYAN}{total_merged}{C.RESET} group(s), deleted {total_deleted} old skills.")
    remaining = len(skill_store.load_all())
    print(f"  Library now contains {C.CYAN}{remaining}{C.RESET} skills.\n")


# ── demo ─────────────────────────────────────────────────────────────────────

def cmd_demo(_args):
    """
    demo

    Runs two built-in exercises (quadratic equation + FizzBuzz) to verify
    that Ollama is running, the model is responding, and scoring works.
    Good first command to run after installation.

    Example:
      sa demo
    """
    from learner import learn

    print(C.header("SKILL AGENT  —  DEMO"))
    print()

    print(f"{C.CYAN}── Demo 1: Quadratic Equation ──{C.RESET}")
    r1 = learn("Solve 2x² - 7x + 3 = 0 for both roots.", "3, 0.5", "math", verbose=True)
    print(f"\n  Final: {C.score_badge(r1['best_score'])}")
    if r1["skill_saved"]:
        print(f"  {C.success('Skill saved: ' + r1['skill_saved']['name'])}")

    print(f"\n{C.CYAN}── Demo 2: FizzBuzz ──{C.RESET}")
    r2 = learn(
        "Write a Python program that prints numbers 1 to 15. "
        "Multiples of 3: print 'Fizz'. Multiples of 5: print 'Buzz'. Both: 'FizzBuzz'.",
        "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz",
        "code",
        verbose=True,
    )
    print(f"\n  Final: {C.score_badge(r2['best_score'])}")
    if r2["skill_saved"]:
        print(f"  {C.success('Skill saved: ' + r2['skill_saved']['name'])}")

    print(f"\n{C.success('Demo complete.')}")
    print(f"  {C.CYAN}sa skills{C.RESET}                   — see the library")
    print(f"  {C.CYAN}sa masslearn exercises/{C.RESET}     — run all exercises")
    print(f"  {C.CYAN}sa query \"your question here\"{C.RESET}  — ask something\n")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(
        prog="sa",
        description=f"{C.BRIGHT}sa{C.RESET} — Skill Agent, a local self-improving AI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Commands:\n"
            "  learn [file]        Learn from an exercise file\n"
            "  query [question]    Ask anything — skills load automatically\n"
            "  skills              List all learned skills\n"
            "  stats               Show library statistics\n"
            "  masslearn <folder>  Learn from every .txt file in a folder\n"
            "  test <folder>       Regression test — score attempt 1 only\n"
            "  consolidate         Merge similar/duplicate skills\n"
            "  forget <id>         Delete a skill by ID\n"
            "  demo                Verify Ollama is running\n\n"
            "Examples:\n"
            "  sa demo\n"
            "  sa learn exercises/math/chain_rule.txt\n"
            "  sa masslearn exercises/\n"
            "  sa test exercises/math/\n"
            '  sa query "Integrate x*sin(x) dx"\n'
            "  sa skills\n"
            "  sa stats\n"
            "  sa consolidate\n"
            "  sa forget a1b2c3d4\n"
        ),
    )

    sub = parser.add_subparsers(dest="command", metavar="command")

    # learn
    learn_p = sub.add_parser("learn", help="Learn from an exercise file",
                              description=cmd_learn.__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    learn_p.add_argument("file", nargs="?", default=None, metavar="file.txt",
                         help="Exercise file path (omit for interactive mode)")

    # query
    query_p = sub.add_parser("query", help="Ask a question with skill retrieval",
                              description=cmd_query.__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    query_p.add_argument("question", nargs="*", default=None, metavar="word",
                         help="Question (omit for interactive mode)")

    # skills
    sub.add_parser("skills", help="List all learned skills",
                   description=cmd_skills.__doc__,
                   formatter_class=argparse.RawDescriptionHelpFormatter)

    # stats
    sub.add_parser("stats", help="Show skill library statistics",
                   description=cmd_stats.__doc__,
                   formatter_class=argparse.RawDescriptionHelpFormatter)

    # masslearn
    ml_p = sub.add_parser("masslearn", help="Learn from every .txt file in a folder",
                           description=cmd_masslearn.__doc__,
                           formatter_class=argparse.RawDescriptionHelpFormatter)
    ml_p.add_argument("folder", metavar="folder", help="Path to exercise folder")

    # test
    test_p = sub.add_parser("test", help="Regression test — score attempt 1 only",
                             description=cmd_test.__doc__,
                             formatter_class=argparse.RawDescriptionHelpFormatter)
    test_p.add_argument("folder", metavar="folder", help="Path to exercise folder")

    # consolidate
    sub.add_parser("consolidate", help="Merge similar/duplicate skills",
                   description=cmd_consolidate.__doc__,
                   formatter_class=argparse.RawDescriptionHelpFormatter)

    # forget
    forget_p = sub.add_parser("forget", help="Delete a skill by ID",
                               description=cmd_forget.__doc__,
                               formatter_class=argparse.RawDescriptionHelpFormatter)
    forget_p.add_argument("skill_id", metavar="id", help="8-character skill ID")

    # demo
    sub.add_parser("demo", help="Run a quick sanity check",
                   description=cmd_demo.__doc__,
                   formatter_class=argparse.RawDescriptionHelpFormatter)

    args = parser.parse_args()

    dispatch = {
        "learn":       cmd_learn,
        "query":       cmd_query,
        "skills":      cmd_skills,
        "stats":       cmd_stats,
        "masslearn":   cmd_masslearn,
        "test":        cmd_test,
        "consolidate": cmd_consolidate,
        "forget":      cmd_forget,
        "demo":        cmd_demo,
    }

    if args.command in dispatch:
        dispatch[args.command](args)
    else:
        # Show a nice banner when called with no args
        print(C.header("SKILL AGENT"))
        print(f"\n  {C.DIM}A local self-improving AI powered by qwen3.5:9b{C.RESET}\n")
        parser.print_help()


if __name__ == "__main__":
    main()
