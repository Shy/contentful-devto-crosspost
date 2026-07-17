"""Typed helpers for JSON returned by external APIs."""

from typing import cast

import httpx

type JsonValue = None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]


def response_json(response: httpx.Response) -> JsonValue:
    """Decode an HTTP response without leaking an untyped value.

    :param response: HTTP response to decode.
    :returns: Parsed JSON, or the response text when decoding fails.
    """
    try:
        return cast(JsonValue, response.json())
    except ValueError:
        return response.text


def as_record(value: JsonValue | object) -> dict[str, JsonValue]:
    """Return a string-keyed JSON object or an empty object.

    :param value: Candidate JSON value.
    :returns: Normalized JSON object.
    """
    if not isinstance(value, dict):
        return {}
    return {str(key): cast(JsonValue, item) for key, item in value.items()}


def as_list(value: JsonValue | object) -> list[JsonValue]:
    """Return a JSON array or an empty array.

    :param value: Candidate JSON value.
    :returns: Normalized JSON array.
    """
    return cast(list[JsonValue], value) if isinstance(value, list) else []


def as_string(value: JsonValue | object) -> str:
    """Return a stripped JSON string or an empty string.

    :param value: Candidate JSON value.
    :returns: Normalized string.
    """
    return value.strip() if isinstance(value, str) else ""


def as_optional_string(value: JsonValue | object) -> str | None:
    """Return a non-empty stripped JSON string when present.

    :param value: Candidate JSON value.
    :returns: Normalized optional string.
    """
    result = as_string(value)
    return result or None


def as_integer(value: JsonValue | object) -> int:
    """Return a JSON integer while excluding booleans.

    :param value: Candidate JSON value.
    :returns: Integer value, or zero when the value is not an integer.
    """
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
