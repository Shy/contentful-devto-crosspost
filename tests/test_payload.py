"""DEV payload parity tests."""

from typing import cast

from contentful_devto.config import Config
from contentful_devto.models import Author, BlogPost
from contentful_devto.payload import build_payload, normalize_tags


def configured() -> Config:
    """Return a complete test configuration."""
    return Config.from_mapping(
        {
            "CONTENTFUL_SPACE_ID": "space",
            "CONTENTFUL_DELIVERY_TOKEN": "cda",
            "DEVTO_API_KEY": "dev",
            "DEVTO_ORG_ID": "3146",
        }
    )


def test_normalize_tags_forces_first_tag_and_caps_at_four() -> None:
    """DEV tag rules match the former extension."""
    assert normalize_tags("Temporal", ["Durable Execution", "Python", "temporal", "Workers"], "Tutorial") == (
        "temporal",
        "durableexecution",
        "python",
        "workers",
    )


def test_build_payload_preserves_extension_behavior() -> None:
    """Payload creation remains draft-only and normalizes Contentful markup."""
    post = BlogPost(
        id="entry",
        title='A "quoted" post',
        slug="quoted-post",
        publish_date="2026-01-10",
        authors=(Author(id="author", name="Mason Egger", slug="mason"),),
        body_markdown='<img src="//images.ctfassets.net/x/y/image.png" alt="demo">\n\nHello **world**.',
        description="A useful post",
        tags=("Python",),
        category="Tutorial",
        cover_image_primary_url="//images.ctfassets.net/x/y/cover.png",
        cover_image_fallback_url=None,
    )

    result = build_payload(post, configured())
    body_markdown = cast(str, result.payload["body_markdown"])

    assert result.payload["published"] is False
    assert result.payload["organization_id"] == 3146
    assert result.payload["canonical_url"] == "https://temporal.io/blog/quoted-post"
    assert result.payload["main_image"] == "https://images.ctfassets.net/x/y/cover.png?w=1000&h=420&fit=fill"
    assert "published: false" in body_markdown
    assert "date: 2026-01-17 15:00 UTC" in body_markdown
    assert "![demo](https://images.ctfassets.net/x/y/image.png)" in body_markdown
    assert result.warnings == ("Converted 1 raw HTML image to Markdown.",)


def test_build_payload_preserves_unmanaged_front_matter_and_collapses_caption_table() -> None:
    """Existing custom metadata and Contentful caption tables survive conversion."""
    post = BlogPost(
        id="entry",
        title="Post",
        slug="post",
        publish_date="2026-01-10",
        authors=(),
        body_markdown="---\nseries: Durable systems\ntitle: Old title\n---\n\n|   |\n|---|\n| A caption |",
    )

    result = build_payload(post, configured())
    body_markdown = cast(str, result.payload["body_markdown"])

    assert "series: Durable systems" in body_markdown
    assert "title: Old title" not in body_markdown
    assert "_A caption_" in body_markdown
    assert result.warnings == ("Converted 1 image caption table to Markdown captions.",)
