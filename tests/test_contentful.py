"""Contentful GraphQL client tests."""

import json

import httpx
import pytest

from contentful_devto.config import Config
from contentful_devto.contentful import ContentfulClient, eligible_authors, posts_for_author
from contentful_devto.errors import CrosspostError


def test_lists_published_posts_and_merges_current_and_legacy_authors(config: Config) -> None:
    """Author discovery uses editorial relationships from published posts."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer cda"
        return httpx.Response(
            200,
            json={
                "data": {
                    "result": {
                        "total": 1,
                        "items": [
                            {
                                "sys": {"id": "post"},
                                "title": "Post",
                                "slug": "post",
                                "publishDate": "2026-01-10T12:00:00Z",
                                "authorsCollection": {
                                    "items": [{"sys": {"id": "one"}, "name": "Mason Egger", "slug": "mason"}]
                                },
                                "person": {"sys": {"id": "two"}, "name": "Legacy Author", "slug": "legacy"},
                            }
                        ],
                    }
                }
            },
        )

    client = ContentfulClient(config, httpx.Client(transport=httpx.MockTransport(handler)))

    posts = client.list_published_posts()

    assert [author.name for author in eligible_authors(posts)] == ["Legacy Author", "Mason Egger"]
    assert [post.title for post in posts_for_author(posts, "one")] == ["Post"]


def test_fetches_full_published_post_by_slug(config: Config) -> None:
    """Direct URL lookup retrieves the fields needed for the DEV payload."""

    def handler(request: httpx.Request) -> httpx.Response:
        request_body = json.loads(request.content)
        assert request_body["variables"] == {"slug": "post"}
        return httpx.Response(
            200,
            json={
                "data": {
                    "result": {
                        "items": [
                            {
                                "sys": {"id": "entry"},
                                "title": "Post",
                                "slug": "post",
                                "publishDate": "2026-01-10T12:00:00Z",
                                "authorsCollection": {"items": []},
                                "person": None,
                                "content": "Body",
                                "metaDescription": "Description",
                                "tags": ["Python"],
                                "category": "Tutorial",
                                "socialCard": {"url": "//images.ctfassets.net/cover"},
                                "featureImage": None,
                            }
                        ]
                    }
                }
            },
        )

    client = ContentfulClient(config, httpx.Client(transport=httpx.MockTransport(handler)))

    post = client.get_published_post("post")

    assert post.body_markdown == "Body"
    assert post.tags == ("Python",)
    assert post.cover_image_primary_url == "//images.ctfassets.net/cover"


def test_rejects_a_non_json_contentful_response(config: Config) -> None:
    """A proxy error page produces a useful Contentful failure."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not JSON</html>")

    client = ContentfulClient(config, httpx.Client(transport=httpx.MockTransport(handler)))

    with pytest.raises(CrosspostError, match="Contentful returned invalid JSON"):
        client.list_published_posts()
