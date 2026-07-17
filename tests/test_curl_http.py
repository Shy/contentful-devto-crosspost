"""System curl HTTP transport tests."""

import subprocess
from pathlib import Path
from unittest.mock import patch

from contentful_devto.curl_http import CurlHttpClient


def test_request_keeps_headers_out_of_process_arguments() -> None:
    """Secrets are piped to curl instead of exposed in its argument list."""

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, '{"id": 42}\n200', "")

    with patch("contentful_devto.curl_http.subprocess.run", side_effect=fake_run) as run:
        response = CurlHttpClient().request(
            "GET",
            "https://dev.to/api/users/me",
            headers={"api-key": "dev-secret"},
        )

    command = run.call_args.args[0]
    assert all("dev-secret" not in argument for argument in command)
    assert run.call_args.kwargs["input"] == "api-key: dev-secret\n"
    assert response.status_code == 200
    assert response.json() == {"id": 42}


def test_json_body_uses_a_private_temporary_file() -> None:
    """Article content is not exposed in curl's process arguments."""
    observed_body = ""

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        nonlocal observed_body
        body_argument = next(argument for argument in command if argument.startswith("@") and argument != "@-")
        observed_body = Path(body_argument.removeprefix("@")).read_text()
        assert all("private draft" not in argument for argument in command)
        return subprocess.CompletedProcess(command, 0, '{"url": "https://dev.to/post"}\n201', "")

    with patch("contentful_devto.curl_http.subprocess.run", side_effect=fake_run):
        response = CurlHttpClient().request(
            "POST",
            "https://dev.to/api/articles",
            headers={"api-key": "dev-secret"},
            json={"article": {"body_markdown": "private draft"}},
        )

    assert observed_body == '{"article": {"body_markdown": "private draft"}}'
    assert response.status_code == 201


def test_response_preserves_rate_limit_headers() -> None:
    """DEV retry metadata survives the curl adapter."""

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        header_path = Path(command[command.index("--dump-header") + 1])
        header_path.write_text("HTTP/2 429\r\nretry-after: 1\r\n\r\n")
        return subprocess.CompletedProcess(command, 0, '{"error": "Retry later"}\n429', "")

    with patch("contentful_devto.curl_http.subprocess.run", side_effect=fake_run):
        response = CurlHttpClient().request(
            "GET",
            "https://dev.to/api/articles/me/all",
            headers={"api-key": "dev-secret"},
        )

    assert response.status_code == 429
    assert response.headers["retry-after"] == "1"
