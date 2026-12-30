"""Groq-backed hint generation and response validation."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

HINT_DIFFICULTIES = ("Difficult", "Medium", "Easy")
_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
_MODEL = "openai/gpt-oss-120b"


class HintServiceError(ValueError):
    """Raised when a safe, usable hint cannot be generated."""


def resolve_api_key(secrets, environment):
    """Read the Groq key from the environment or supported Streamlit secrets."""
    groq_secrets = secrets.get("groq", {})
    return (
        environment.get("GROQ_API_KEY")
        or secrets.get("GROQ_API_KEY")
        or groq_secrets.get("api_key")
    )


def api_key_source_status(secrets, environment):
    """Report configured Groq key locations without exposing their values."""
    groq_secrets = secrets.get("groq", {})
    environment_key = environment.get("GROQ_API_KEY")
    root_key = secrets.get("GROQ_API_KEY")
    section_key = groq_secrets.get("api_key")
    return {
        "environment GROQ_API_KEY": bool(environment_key and environment_key.strip()),
        "Streamlit GROQ_API_KEY": bool(root_key and root_key.strip()),
        "Streamlit [groq].api_key": bool(section_key and section_key.strip()),
    }


def _normalized_hint(hint):
    return " ".join(re.findall(r"[a-z0-9]+", hint.casefold()))


def _validate_hint(clue, target_word, previous_hints):
    if not isinstance(clue, str):
        raise HintServiceError("Groq returned an invalid hint.")
    clue = clue.strip()
    if not clue or len(clue) > 400:
        raise HintServiceError("Groq returned an invalid hint.")

    target_pattern = r"(?<![a-z])" + re.escape(target_word.casefold()) + r"(?![a-z])"
    if re.search(target_pattern, clue.casefold()):
        raise HintServiceError("The generated hint revealed the answer. Try again.")

    normalized = _normalized_hint(clue)
    if any(_normalized_hint(previous) == normalized for previous in previous_hints):
        raise HintServiceError("Groq repeated a previous hint. Try again.")
    return clue


def _http_error_detail(error, target_word):
    try:
        payload = json.loads(error.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = None
    if not isinstance(payload, dict):
        return _http_error_fallback(error)

    details = payload.get("error")
    if not isinstance(details, dict):
        return _http_error_fallback(error)

    parts = []
    code = details.get("code")
    if isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_.-]+", code):
        parts.append(code)

    message = details.get("message")
    if isinstance(message, str):
        message = re.sub(
            r"(?i)bearer\s+[^\s,;]+", "Bearer [redacted]", message
        )
        message = re.sub(r"\bgsk_[a-zA-Z0-9_-]+\b", "[redacted API key]", message)
        if target_word:
            message = re.sub(
                re.escape(target_word), "[hidden word]", message, flags=re.IGNORECASE
            )
        message = " ".join(message.split())[:240]
        if message:
            parts.append(message)
    if not parts:
        return _http_error_fallback(error)
    return ": " + " — ".join(parts)


def _http_error_fallback(error):
    if error.code == 403:
        return (
            f": access denied for model {_MODEL}. Check that the Groq key and "
            "account are allowed to use this model."
        )
    return ""


def generate_hint(
    api_key,
    target_word,
    category,
    previous_guesses,
    previous_hints,
):
    """Generate the next progressive clue without returning the target word."""
    if len(previous_hints) >= len(HINT_DIFFICULTIES):
        raise HintServiceError("You have used all available hints.")
    if not api_key or not api_key.strip():
        raise HintServiceError(
            "Add GROQ_API_KEY to Streamlit secrets or the environment to request hints."
        )

    difficulty = HINT_DIFFICULTIES[len(previous_hints)]
    context = {
        "target_word": target_word,
        "category": category,
        "previous_guesses": list(previous_guesses),
        "previous_hints": list(previous_hints),
        "difficulty": difficulty,
    }
    request_body = {
        "model": _MODEL,
        "temperature": 0.7,
        "max_tokens": 100,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Write one short, helpful semantic clue for the hidden target. "
                    "Never say or spell the target word, never use it in a phrase, "
                    "and do not give the answer directly. Make this clue distinct "
                    "from every previous hint. Follow the requested difficulty: "
                    "Difficult is broad and subtle, Medium is more specific, and "
                    "Easy is clear but still does not reveal the answer. Return "
                    "only the clue, without a label, quotation marks, or markdown."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(context, ensure_ascii=True),
            },
        ],
    }
    request = Request(
        _ENDPOINT,
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=25) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise HintServiceError(
            f"Groq could not generate a hint (HTTP {error.code})"
            f"{_http_error_detail(error, target_word)}."
        ) from error
    except (URLError, TimeoutError) as error:
        raise HintServiceError("Could not connect to Groq. Please try again.") from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HintServiceError("Groq returned an unreadable response.") from error

    try:
        clue = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise HintServiceError("Groq returned an unexpected response.") from error
    return _validate_hint(clue, target_word, previous_hints)
