"""DEV API client tests."""

import json

import httpx
import pytest

from contentful_devto.config import Config
from contentful_devto.devto import DevtoClient, Duplicate
from contentful_devto.errors import CrosspostError
from contentful_devto.models import DevArticle


def test_verifies_user_and_temporal_membership(config: Config) -> None:
    """The personal DEV key must belong to a Temporal organization member."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-key"] == "dev-secret"
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": 42, "username": "mason", "name": "Mason"})
        return httpx.Response(200, json=[{"id": 42, "username": "mason"}])

    client = DevtoClient(config, httpx.Client(transport=httpx.MockTransport(handler)))

    assert client.verify_user_and_membership().username == "mason"


def test_rejects_an_incomplete_dev_user_response(config: Config) -> None:
    """An incomplete authenticated-user response stops before membership lookup."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={})

    client = DevtoClient(config, httpx.Client(transport=httpx.MockTransport(handler)))

    with pytest.raises(CrosspostError, match="DEV did not return a valid authenticated user"):
        client.verify_user_and_membership()

    assert len(requests) == 1


def test_retries_a_short_dev_rate_limit(config: Config) -> None:
    """A short DEV rate limit is retried using the server-provided delay."""
    requests: list[httpx.Request] = []
    delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"retry-after": "1"}, json={"error": "Retry later"})
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": 42, "username": "mason"})
        return httpx.Response(200, json=[{"id": 42, "username": "mason"}])

    client = DevtoClient(
        config,
        httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=delays.append,
    )

    assert client.verify_user_and_membership().username == "mason"
    assert delays == [1.0]
    assert len(requests) == 3


def test_reports_repeated_dev_rate_limits(config: Config) -> None:
    """Repeated throttling stops after bounded retries with a clear instruction."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, headers={"retry-after": "1"}, json={"error": "Retry later"})

    client = DevtoClient(
        config,
        httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _seconds: None,
    )

    with pytest.raises(CrosspostError, match="DEV rate limit reached after 3 attempts. Wait 1 second"):
        client.verify_user_and_membership()

    assert len(requests) == 3


def test_duplicate_lookup_uses_rate_limit_safe_page_sizes(config: Config) -> None:
    """Duplicate checks stay below DEV's page-size throttling threshold."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[])

    client = DevtoClient(config, httpx.Client(transport=httpx.MockTransport(handler)))

    assert client.find_duplicate("https://temporal.io/blog/not-on-dev") is None
    assert len(requests) == 2
    assert all(request.url.params["per_page"] == "30" for request in requests)


def test_create_draft_enforces_unpublished_and_organization(config: Config) -> None:
    """Callers cannot accidentally publish or target a different organization."""

    def handler(request: httpx.Request) -> httpx.Response:
        request_body = json.loads(request.content)["article"]
        assert request_body["published"] is False
        assert request_body["organization_id"] == 3146
        return httpx.Response(
            201,
            json={
                "id": 123,
                "url": "https://dev.to/temporalio/post",
                "canonical_url": "https://temporal.io/blog/post",
                "published": False,
            },
        )

    client = DevtoClient(config, httpx.Client(transport=httpx.MockTransport(handler)))

    article = client.create_draft({"title": "Post", "published": True, "organization_id": 999})

    assert article.url == "https://dev.to/temporalio/post"


def test_owned_scheduled_duplicate_uses_article_editor() -> None:
    """A scheduled article uses its authenticated article-scoped edit route."""
    duplicate = Duplicate(
        article=DevArticle(
            url="https://dev.to/temporalio/scheduled-post",
            canonical_url="https://temporal.io/blog/scheduled-post",
        ),
        scope="user",
    )

    assert duplicate.open_url == "https://dev.to/temporalio/scheduled-post/edit"
