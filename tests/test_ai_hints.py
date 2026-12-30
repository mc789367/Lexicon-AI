import io
import json
from urllib.error import HTTPError
from unittest.mock import patch

import pytest

from ai_hints import (
    HintServiceError,
    api_key_source_status,
    generate_hint,
    resolve_api_key,
)


def _response(clue):
    return io.BytesIO(
        json.dumps({"choices": [{"message": {"content": clue}}]}).encode("utf-8")
    )


def test_api_key_supports_streamlit_root_and_section_secrets():
    assert resolve_api_key({"GROQ_API_KEY": "root-key"}, {}) == "root-key"
    assert resolve_api_key({"groq": {"api_key": "section-key"}}, {}) == "section-key"
    assert resolve_api_key({}, {"GROQ_API_KEY": "environment-key"}) == "environment-key"


def test_api_key_status_reports_presence_without_revealing_values():
    status = api_key_source_status(
        {"GROQ_API_KEY": "root-key", "groq": {"api_key": ""}},
        {"GROQ_API_KEY": ""},
    )

    assert status == {
        "environment GROQ_API_KEY": False,
        "Streamlit GROQ_API_KEY": True,
        "Streamlit [groq].api_key": False,
    }


def test_hint_request_includes_game_context_and_progressive_difficulty():
    with patch("ai_hints.urlopen", return_value=_response("It moves slowly over ice.")) as call:
        clue = generate_hint(
            "test-key",
            "glacier",
            "Nature",
            ["mountain", "ice"],
            ["A vast frozen landscape."],
        )

    assert clue == "It moves slowly over ice."
    request = call.call_args.args[0]
    body = json.loads(request.data)
    prompt_context = json.loads(body["messages"][1]["content"])
    assert body["model"] == "openai/gpt-oss-120b"
    assert prompt_context == {
        "target_word": "glacier",
        "category": "Nature",
        "previous_guesses": ["mountain", "ice"],
        "previous_hints": ["A vast frozen landscape."],
        "difficulty": "Medium",
    }
    assert request.get_header("Authorization") == "Bearer test-key"


@pytest.mark.parametrize(
    ("clue", "previous_hints", "message"),
    [
        ("A glacier forms slowly.", [], "revealed the answer"),
        ("in a cold region", ["In a cold region!"], "repeated a previous hint"),
    ],
)
def test_hint_rejects_answer_leaks_and_repeated_clues(
    clue, previous_hints, message
):
    with patch("ai_hints.urlopen", return_value=_response(clue)):
        with pytest.raises(HintServiceError, match=message):
            generate_hint("test-key", "glacier", "Nature", [], previous_hints)


def test_hint_limit_is_checked_before_calling_groq():
    with patch("ai_hints.urlopen") as call:
        with pytest.raises(HintServiceError, match="all available hints"):
            generate_hint(
                "test-key",
                "glacier",
                "Nature",
                [],
                ["first", "second", "third"],
            )

    call.assert_not_called()


def test_missing_api_key_returns_configuration_error():
    with patch("ai_hints.urlopen") as call:
        with pytest.raises(HintServiceError, match="GROQ_API_KEY"):
            generate_hint("", "glacier", "Nature", [], [])

    call.assert_not_called()


def test_groq_http_error_includes_safe_provider_details():
    response_body = json.dumps(
        {
            "error": {
                "code": "model_access_denied",
                "message": (
                    "Access denied for Glacier. Token gsk_secretvalue cannot "
                    "use this model."
                ),
            }
        }
    ).encode("utf-8")
    error = HTTPError(
        "https://api.groq.com",
        403,
        "Forbidden",
        {},
        io.BytesIO(response_body),
    )

    with patch("ai_hints.urlopen", side_effect=error):
        with pytest.raises(HintServiceError) as raised:
            generate_hint("test-key", "glacier", "Nature", [], [])

    message = str(raised.value)
    assert "HTTP 403" in message
    assert "model_access_denied" in message
    assert "[hidden word]" in message
    assert "gsk_secretvalue" not in message


def test_groq_403_without_json_details_names_model_and_access_check():
    error = HTTPError(
        "https://api.groq.com",
        403,
        "Forbidden",
        {},
        io.BytesIO(b"Forbidden"),
    )

    with patch("ai_hints.urlopen", side_effect=error):
        with pytest.raises(HintServiceError) as raised:
            generate_hint("test-key", "glacier", "Nature", [], [])

    assert "HTTP 403" in str(raised.value)
    assert "openai/gpt-oss-120b" in str(raised.value)
    assert "allowed to use this model" in str(raised.value)
