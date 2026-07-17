"""DEV API client tests."""

import json

import httpx

from contentful_devto.config import Config
from contentful_devto.devto import DevtoClient, Duplicate
from contentful_devto.models import DevArticle


def configured() -> Config:
    """Return a complete test configuration."""
    return Config.from_mapping(
        {
            "CONTENTFUL_SPACE_ID": "space",
            "CONTENTFUL_DELIVERY_TOKEN": "cda",
            "DEVTO_API_KEY": "dev-secret",
        }
    )


def test_verifies_user_and_temporal_membership() -> None:
    """The personal DEV key must belong to a Temporal organization member."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-key"] == "dev-secret"
        if request.url.path == "/api/users/me":
            return httpx.Response(200, json={"id": 42, "username": "mason", "name": "Mason"})
        return httpx.Response(200, json=[{"id": 42, "username": "mason"}])

    client = DevtoClient(configured(), httpx.Client(transport=httpx.MockTransport(handler)))

    assert client.verify_user_and_membership().username == "mason"


def test_create_draft_enforces_unpublished_and_organization() -> None:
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

    client = DevtoClient(configured(), httpx.Client(transport=httpx.MockTransport(handler)))

    article = client.create_draft({"title": "Post", "published": True, "organization_id": 999})

    assert article.url == "https://dev.to/temporalio/post"
    assert article.published is False


def test_owned_scheduled_duplicate_uses_article_editor() -> None:
    """A scheduled article uses its authenticated article-scoped edit route."""
    duplicate = Duplicate(
        article=DevArticle(
            id=4135027,
            url="https://dev.to/temporalio/scheduled-post",
            canonical_url="https://temporal.io/blog/scheduled-post",
            published=True,
        ),
        scope="user",
    )

    assert duplicate.open_url == "https://dev.to/temporalio/scheduled-post/edit"
