"""DEV/Forem API operations for organization drafts."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from contentful_devto.config import Config
from contentful_devto.curl_http import CurlHttpClient
from contentful_devto.errors import CrosspostError
from contentful_devto.json_values import (
    JsonValue,
    as_integer,
    as_list,
    as_optional_string,
    as_record,
    as_string,
    response_json,
)
from contentful_devto.models import DevArticle, DevUser

DEV_API_BASE = "https://dev.to/api"
ACCEPT = "application/vnd.forem.api-v1+json"
MAX_PAGES = 50
PER_PAGE = 30
MAX_REQUEST_ATTEMPTS = 3
MAX_AUTOMATIC_RETRY_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class Duplicate:
    """An existing DEV article with the same canonical URL."""

    article: DevArticle
    scope: str

    @property
    def open_url(self) -> str:
        """Return an edit URL for owned drafts and a public URL otherwise."""
        if self.scope == "user":
            return self.article.edit_url
        return self.article.url


class DevtoClient:
    """A synchronous authenticated DEV API client."""

    def __init__(
        self,
        config: Config,
        client: httpx.Client | CurlHttpClient,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Initialize the client.

        :param config: Validated application configuration.
        :param client: Shared HTTP client owned by the caller.
        :param sleep: Delay function used for short rate-limit retries.
        """
        self._config = config
        self._client = client
        self._sleep = sleep

    def verify_user_and_membership(self) -> DevUser:
        """Verify the DEV key and required organization membership.

        :returns: Authenticated DEV user.
        :raises CrosspostError: If the key is invalid or the user is not a member.
        """
        user_data = as_record(self._request("GET", "/users/me"))
        user = DevUser(
            id=as_integer(user_data.get("id")) or as_integer(user_data.get("user_id")),
            username=as_string(user_data.get("username")),
        )
        if user.id <= 0 or not user.username:
            raise CrosspostError("DEV did not return a valid authenticated user.")
        for page in range(1, MAX_PAGES + 1):
            members = as_list(
                self._request(
                    "GET",
                    f"/organizations/{quote(self._config.devto_org_username)}/users?page={page}&per_page={PER_PAGE}",
                )
            )
            if any(_member_matches(as_record(member), user) for member in members):
                return user
            if len(members) < PER_PAGE:
                break
        raise CrosspostError(f"DEV account @{user.username} is not a member of @{self._config.devto_org_username}.")

    def find_duplicate(self, canonical_url: str) -> Duplicate | None:
        """Find an owned or organization article by canonical URL.

        :param canonical_url: Original source URL.
        :returns: Existing article and scope, if any.
        """
        duplicate = self._find_in_pages("/articles/me/all", canonical_url)
        if duplicate:
            return Duplicate(article=duplicate, scope="user")
        organization_path = f"/organizations/{quote(self._config.devto_org_username)}/articles"
        duplicate = self._find_in_pages(organization_path, canonical_url, authenticated=False)
        return Duplicate(article=duplicate, scope="organization") if duplicate else None

    def create_draft(self, payload: dict[str, object]) -> DevArticle:
        """Create an unpublished DEV organization article.

        :param payload: Validated DEV article payload.
        :returns: Newly created article.
        """
        safe_payload = {**payload, "published": False, "organization_id": self._config.devto_org_id}
        article = as_record(self._request("POST", "/articles", json_body={"article": safe_payload}))
        return _article(article)

    def _find_in_pages(self, path: str, canonical_url: str, *, authenticated: bool = True) -> DevArticle | None:
        for page in range(1, MAX_PAGES + 1):
            separator = "&" if "?" in path else "?"
            items = as_list(
                self._request(
                    "GET",
                    f"{path}{separator}page={page}&per_page={PER_PAGE}",
                    authenticated=authenticated,
                )
            )
            for item in items:
                article = _article(as_record(item))
                if article.canonical_url == canonical_url:
                    return article
            if len(items) < PER_PAGE:
                return None
        return None

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, object] | None = None,
        authenticated: bool = True,
    ) -> JsonValue:
        headers = {"accept": ACCEPT, "user-agent": "contentful-devto/0.1"}
        if authenticated:
            headers["api-key"] = self._config.devto_api_key
        for attempt in range(1, MAX_REQUEST_ATTEMPTS + 1):
            try:
                response = self._client.request(method, f"{DEV_API_BASE}{path}", headers=headers, json=json_body)
                response.raise_for_status()
                return response_json(response)
            except httpx.HTTPStatusError as error:
                if error.response.status_code == 429:
                    retry_after = error.response.headers.get("retry-after")
                    retry_delay = _automatic_retry_delay(retry_after)
                    if retry_delay is not None and attempt < MAX_REQUEST_ATTEMPTS:
                        self._sleep(retry_delay)
                        continue
                    instruction = _retry_instruction(retry_after)
                    attempts = f" after {attempt} attempts" if attempt > 1 else ""
                    raise CrosspostError(f"DEV rate limit reached{attempts}. {instruction}") from error
                detail = _error_detail(response_json(error.response))
                suffix = f": {detail}" if detail else "."
                if error.response.status_code == 422 and "organization" in detail.lower():
                    message = "Your DEV account may not be allowed to post under this organization."
                    raise CrosspostError(message) from error
                raise CrosspostError(f"DEV returned {error.response.status_code} on {method} {path}{suffix}") from error
            except httpx.HTTPError as error:
                raise CrosspostError(f"Could not reach DEV: {error}") from error
        raise AssertionError("DEV request retry loop exited unexpectedly")


def _article(value: dict[str, JsonValue]) -> DevArticle:
    url = as_string(value.get("url"))
    if not url:
        raise CrosspostError("DEV returned an article without a URL.")
    return DevArticle(
        url=url,
        canonical_url=as_optional_string(value.get("canonical_url")),
    )


def _member_matches(member: dict[str, JsonValue], user: DevUser) -> bool:
    member_id = as_integer(member.get("id")) or as_integer(member.get("user_id"))
    return as_string(member.get("username")) == user.username or member_id == user.id


def _error_detail(value: JsonValue) -> str:
    if isinstance(value, str):
        return value
    record = as_record(value)
    direct = record.get("error") or record.get("message")
    if isinstance(direct, str):
        return direct
    errors = as_list(record.get("errors"))
    return ", ".join(str(error) for error in errors)


def _automatic_retry_delay(retry_after: str | None) -> float | None:
    if retry_after is None:
        return None
    try:
        delay = float(retry_after)
    except ValueError:
        return None
    if 0 <= delay <= MAX_AUTOMATIC_RETRY_SECONDS:
        return delay
    return None


def _retry_instruction(retry_after: str | None) -> str:
    if retry_after is None:
        return "Try again shortly."
    unit = "second" if retry_after == "1" else "seconds"
    return f"Wait {retry_after} {unit} and try again."
