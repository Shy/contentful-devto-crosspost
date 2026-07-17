"""Small system-curl adapter for DEV requests."""

import json as json_module
import subprocess
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx


class CurlHttpClient:
    """Expose system curl through the subset of the httpx client interface we use."""

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        json: object | None = None,
    ) -> httpx.Response:
        """Send a request without placing credentials or article content in process arguments.

        :param method: HTTP method.
        :param url: Absolute request URL.
        :param headers: Request headers, piped to curl over standard input.
        :param json: Optional JSON-compatible request body.
        :returns: Response represented as an httpx response object.
        :raises httpx.RequestError: If curl cannot complete the request.
        """
        with TemporaryDirectory(prefix="contentful-devto-") as temporary_directory:
            temporary_path = Path(temporary_directory)
            body_path = temporary_path / "request.json" if json is not None else None
            if body_path is not None:
                body_path.write_text(json_module.dumps(json), encoding="utf-8")
            return self._run(
                method,
                url,
                headers,
                body_path=body_path,
                header_path=temporary_path / "response.headers",
            )

    def _run(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        *,
        body_path: Path | None,
        header_path: Path,
    ) -> httpx.Response:
        request = httpx.Request(method, url)
        normalized_headers = dict(headers)
        if body_path is not None and not any(name.lower() == "content-type" for name in normalized_headers):
            normalized_headers["Content-Type"] = "application/json"
        header_input = "".join(f"{name}: {value}\n" for name, value in normalized_headers.items())
        command = [
            "curl",
            "--silent",
            "--show-error",
            "--request",
            method,
            "--header",
            "@-",
            "--output",
            "-",
            "--write-out",
            "\n%{http_code}",
            "--dump-header",
            str(header_path),
        ]
        if body_path is not None:
            command.extend(("--data-binary", f"@{body_path}"))
        command.append(url)

        try:
            completed = subprocess.run(
                command,
                input=header_input,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise httpx.RequestError(f"curl could not send the request: {error}", request=request) from error
        if completed.returncode != 0:
            detail = completed.stderr.strip() or f"curl exited with status {completed.returncode}"
            raise httpx.RequestError(detail, request=request)

        body, separator, status_text = completed.stdout.rpartition("\n")
        if not separator or not status_text.isdigit():
            raise httpx.RequestError("curl returned a response without an HTTP status.", request=request)
        raw_headers = header_path.read_text(encoding="utf-8") if header_path.exists() else ""
        return httpx.Response(
            int(status_text),
            headers=_response_headers(raw_headers),
            content=body.encode(),
            request=request,
        )


def _response_headers(raw_headers: str) -> dict[str, str]:
    normalized = raw_headers.replace("\r\n", "\n")
    blocks = [block for block in normalized.split("\n\n") if block.startswith("HTTP/")]
    if not blocks:
        return {}
    headers: dict[str, str] = {}
    for line in blocks[-1].splitlines()[1:]:
        name, separator, value = line.partition(":")
        if separator:
            headers[name.strip()] = value.strip()
    return headers
