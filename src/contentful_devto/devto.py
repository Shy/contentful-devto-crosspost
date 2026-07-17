"""DEV/Forem API operations for organization drafts."""

from dataclasses import dataclass
from typing import cast
from urllib.parse import quote

import httpx

from contentful_devto.config import Config
from contentful_devto.contentful import JsonValue
from contentful_devto.errors import CrosspostError
from contentful_devto.models import DevArticle, DevUser

DEV_API_BASE = "https://dev.to/api"
ACCEPT = "application/vnd.forem.api-v1+json"
MAX_PAGES = 5
PER_PAGE = 1000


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

    def __init__(self, config: Config, client: httpx.Client | None = None) -> None:
        """Initialize the client.

        :param config: Validated application configuration.
        :param client: Optional HTTP client for tests or connection reuse.
        """
        self._config = config
        self._client = client or httpx.Client(timeout=30)

    def verify_user_and_membership(self) -> DevUser:
        """Verify the DEV key and required organization membership.

        :returns: Authenticated DEV user.
        :raises CrosspostError: If the key is invalid or the user is not a member.
        """
        user_data = _record(self._request("GET", "/users/me"))
        user = DevUser(
            id=_integer(user_data.get("id")) or _integer(user_data.get("user_id")),
            username=_string(user_data.get("username")),
            name=_optional_string(user_data.get("name")),
        )
        for page in range(1, MAX_PAGES + 1):
            members = _list(
                self._request(
                    "GET",
                    f"/organizations/{quote(self._config.devto_org_username)}/users?page={page}&per_page={PER_PAGE}",
                )
            )
            if any(_member_matches(_record(member), user) for member in members):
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
        article = _record(self._request("POST", "/articles", json_body={"article": safe_payload}))
        return _article(article)

    def _find_in_pages(self, path: str, canonical_url: str, *, authenticated: bool = True) -> DevArticle | None:
        for page in range(1, MAX_PAGES + 1):
            separator = "&" if "?" in path else "?"
            items = _list(
                self._request(
                    "GET",
                    f"{path}{separator}page={page}&per_page={PER_PAGE}",
                    authenticated=authenticated,
                )
            )
            for item in items:
                article = _article(_record(item))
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
        try:
            response = self._client.request(method, f"{DEV_API_BASE}{path}", headers=headers, json=json_body)
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            detail = _error_detail(cast(JsonValue, _safe_json(error.response)))
            suffix = f": {detail}" if detail else "."
            if error.response.status_code == 422 and "organization" in detail.lower():
                raise CrosspostError("Your DEV account may not be allowed to post under this organization.") from error
            raise CrosspostError(f"DEV returned {error.response.status_code} on {method} {path}{suffix}") from error
        except httpx.HTTPError as error:
            raise CrosspostError(f"Could not reach DEV: {error}") from error
        return cast(JsonValue, _safe_json(response))


def _safe_json(response: httpx.Response) -> object:
    try:
        return cast(object, response.json())
    except ValueError:
        return response.text


def _article(value: dict[str, JsonValue]) -> DevArticle:
    url = _string(value.get("url"))
    if not url:
        raise CrosspostError("DEV returned an article without a URL.")
    article_id = _integer(value.get("id"))
    if article_id <= 0:
        raise CrosspostError("DEV returned an article without an ID.")
    return DevArticle(
        id=article_id,
        url=url,
        canonical_url=_optional_string(value.get("canonical_url")),
        published=value.get("published") is True,
    )


def _member_matches(member: dict[str, JsonValue], user: DevUser) -> bool:
    member_id = _integer(member.get("id")) or _integer(member.get("user_id"))
    return _string(member.get("username")) == user.username or (user.id > 0 and member_id == user.id)


def _error_detail(value: JsonValue) -> str:
    if isinstance(value, str):
        return value
    record = _record(value)
    direct = record.get("error") or record.get("message")
    if isinstance(direct, str):
        return direct
    errors = _list(record.get("errors"))
    return ", ".join(str(error) for error in errors)


def _record(value: JsonValue | object) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        return {}
    return {str(key): cast(JsonValue, item) for key, item in value.items()}


def _list(value: JsonValue | object) -> list[JsonValue]:
    return cast(list[JsonValue], value) if isinstance(value, list) else []


def _string(value: JsonValue | object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _optional_string(value: JsonValue | object) -> str | None:
    result = _string(value)
    return result or None


def _integer(value: JsonValue | object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
