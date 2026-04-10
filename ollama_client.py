"""
Thin wrapper around the Ollama /api/chat endpoint.
Handles thinking mode, error reporting, and multi-turn conversations.
"""
import requests
from config import OLLAMA_BASE_URL, MODEL, ENABLE_THINKING, CONTEXT_WINDOW, REQUEST_TIMEOUT


def chat(
    messages: list[dict],
    system:   str  = None,
    thinking: bool = None,
) -> tuple[str, str]:
    """
    Send a chat request to Ollama.

    Returns:
        (thinking_content, response_content)
        thinking_content is "" if thinking is disabled or unsupported.
    """
    if thinking is None:
        thinking = ENABLE_THINKING

    payload: dict = {
        "model":  MODEL,
        "think":  thinking,
        "options": {
            "temperature":    1.0 if thinking else 0.7,
            "top_p":          0.95,
            "top_k":          20,
            "presence_penalty": 1.5,
            "num_ctx":        CONTEXT_WINDOW,
        },
    }

    # Build message list — system message always first
    full_messages = []
    if system:
        full_messages.append({"role": "system", "content": system})
    full_messages.extend(messages)
    payload["messages"] = full_messages

    # Use streaming so long thinking responses don't trigger a read timeout.
    # We accumulate the full stream and return when done.
    payload["stream"] = True

    try:
        resp = requests.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json=payload,
            timeout=(10, REQUEST_TIMEOUT),  # (connect, read) — read covers full stream
            stream=True,
        )
        resp.raise_for_status()
    except requests.exceptions.Timeout:
        raise RuntimeError(
            f"Ollama request timed out ({REQUEST_TIMEOUT}s). "
            "Try increasing REQUEST_TIMEOUT in config.py, or check if the model is loaded."
        )
    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            "Cannot connect to Ollama at localhost:11434. "
            "Make sure it is running: `ollama serve`"
        )
    except requests.exceptions.HTTPError as e:
        raise RuntimeError(f"Ollama HTTP error: {e}")

    import json as _json
    think_parts   = []
    content_parts = []

    for raw_line in resp.iter_lines():
        if not raw_line:
            continue
        try:
            chunk = _json.loads(raw_line)
        except _json.JSONDecodeError:
            continue
        msg = chunk.get("message", {})
        if msg.get("thinking"):
            think_parts.append(msg["thinking"])
        if msg.get("content"):
            content_parts.append(msg["content"])
        if chunk.get("done"):
            break

    return "".join(think_parts), "".join(content_parts)


def chat_simple(prompt: str, system: str = None, thinking: bool = False) -> str:
    """Single-turn convenience wrapper. Returns only the content string."""
    _, content = chat(
        [{"role": "user", "content": prompt}],
        system=system,
        thinking=thinking,
    )
    return content
