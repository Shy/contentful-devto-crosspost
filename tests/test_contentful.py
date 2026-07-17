"""Contentful GraphQL client tests."""

import json

import httpx

from contentful_devto.config import Config
from contentful_devto.contentful import ContentfulClient, eligible_authors, posts_for_author


def configured() -> Config:
    """Return a complete test configuration."""
    return Config.from_mapping(
        {
            "CONTENTFUL_SPACE_ID": "space",
            "CONTENTFUL_DELIVERY_TOKEN": "cda",
            "DEVTO_API_KEY": "dev",
        }
    )


def test_lists_published_posts_and_merges_current_and_legacy_authors() -> None:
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

    client = ContentfulClient(configured(), httpx.Client(transport=httpx.MockTransport(handler)))

    posts = client.list_published_posts()

    assert [author.name for author in eligible_authors(posts)] == ["Legacy Author", "Mason Egger"]
    assert [post.title for post in posts_for_author(posts, "one")] == ["Post"]


def test_fetches_full_published_post_by_slug() -> None:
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

    client = ContentfulClient(configured(), httpx.Client(transport=httpx.MockTransport(handler)))

    post = client.get_published_post("post")

    assert post.body_markdown == "Body"
    assert post.tags == ("Python",)
    assert post.cover_image_primary_url == "//images.ctfassets.net/cover"
