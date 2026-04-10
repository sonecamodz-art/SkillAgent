"""
Terminal color helpers.
Gracefully falls back to empty strings if colorama is unavailable.
"""
try:
    import colorama
    colorama.init(autoreset=True)
    RED    = colorama.Fore.RED
    GREEN  = colorama.Fore.GREEN
    YELLOW = colorama.Fore.YELLOW
    BLUE   = colorama.Fore.BLUE
    CYAN   = colorama.Fore.CYAN
    MAGENTA= colorama.Fore.MAGENTA
    WHITE  = colorama.Fore.WHITE
    DIM    = colorama.Style.DIM
    BRIGHT = colorama.Style.BRIGHT
    RESET  = colorama.Style.RESET_ALL
    HAS_COLOR = True
except ImportError:
    RED = GREEN = YELLOW = BLUE = CYAN = MAGENTA = WHITE = ""
    DIM = BRIGHT = RESET = ""
    HAS_COLOR = False


def score_color(score: float) -> str:
    """Return color code for a 0-1 score."""
    if score >= 0.90:
        return GREEN
    elif score >= 0.60:
        return YELLOW
    return RED


def score_badge(score: float) -> str:
    """Colored score string e.g. '100%' in green."""
    return f"{score_color(score)}{score:.0%}{RESET}"


def bar(improvement: float, width: int = 20) -> str:
    """Filled progress bar for improvement value."""
    filled = max(0, int(improvement * width))
    color  = score_color(improvement)
    return f"{color}{'█' * filled}{'░' * (width - filled)}{RESET}"


def header(text: str, width: int = 52) -> str:
    """Centered header inside a box."""
    pad   = max(0, width - len(text) - 2)
    left  = pad // 2
    right = pad - left
    return (
        f"{CYAN}╔{'═' * width}╗\n"
        f"║{' ' * left}{BRIGHT}{text}{RESET}{CYAN}{' ' * right}║\n"
        f"╚{'═' * width}╝{RESET}"
    )


def section(text: str) -> str:
    return f"{CYAN}{'─' * 60}{RESET}\n{BRIGHT}{text}{RESET}"


def success(text: str) -> str:
    return f"{GREEN}✓{RESET}  {text}"


def warn(text: str) -> str:
    return f"{YELLOW}⚠{RESET}  {text}"


def error(text: str) -> str:
    return f"{RED}✗{RESET}  {text}"


def info(text: str) -> str:
    return f"{CYAN}·{RESET}  {text}"


def progress_bar(current: int, total: int, width: int = 28) -> str:
    """Compact progress bar: [████░░░░] 3/10 (30%)"""
    pct    = current / max(total, 1)
    filled = int(width * pct)
    bar_s  = "█" * filled + "░" * (width - filled)
    col    = GREEN if pct >= 0.9 else YELLOW if pct >= 0.5 else CYAN
    return f"{col}[{bar_s}]{RESET} {current}/{total} ({pct:.0%})"


def domain_color(problem_type: str) -> str:
    return {
        "math":    CYAN,
        "code":    GREEN,
        "general": YELLOW,
    }.get(problem_type.lower(), WHITE)


def domain_badge(problem_type: str) -> str:
    col = domain_color(problem_type)
    tag = problem_type.upper()[:4]
    return f"{col}[{tag}]{RESET}"
