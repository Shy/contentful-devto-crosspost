"""Interactive repost workflow tests."""

from unittest.mock import patch

import click
from click.testing import CliRunner

from contentful_devto.cli import _prompt_discovery_mode, _repost
from contentful_devto.config import Config
from contentful_devto.devto import DevtoClient, Duplicate
from contentful_devto.models import Author, BlogPost, DevArticle, DevUser


class FakeDevtoClient(DevtoClient):
    """Record draft creation without making HTTP requests."""

    def __init__(self) -> None:
        self.created_payload: dict[str, object] | None = None

    def verify_user_and_membership(self) -> DevUser:
        """Return a verified Temporal member."""
        return DevUser(id=42, username="mason", name="Mason")

    def find_duplicate(self, canonical_url: str) -> Duplicate | None:
        """Return no duplicate for the test post."""
        return None

    def create_draft(self, payload: dict[str, object]) -> DevArticle:
        """Record and return a fake unpublished article."""
        self.created_payload = payload
        return DevArticle(
            id=123,
            url="https://dev.to/temporalio/post",
            canonical_url="https://temporal.io/blog/post",
            published=False,
        )


def configured() -> Config:
    """Return a complete test configuration."""
    return Config.from_mapping(
        {
            "CONTENTFUL_SPACE_ID": "space",
            "CONTENTFUL_DELIVERY_TOKEN": "cda",
            "DEVTO_API_KEY": "dev",
        }
    )


def post() -> BlogPost:
    """Return a complete test post."""
    return BlogPost(
        id="entry",
        title="Post",
        slug="post",
        publish_date="2026-01-10",
        authors=(Author(id="author", name="Mason Egger", slug="mason"),),
        body_markdown="Body",
    )


@click.command()
def menu_command() -> None:
    """Expose the discovery menu for terminal rendering tests."""
    click.echo(f"selected={_prompt_discovery_mode()}")


def test_discovery_menu_is_multiline_and_colored() -> None:
    """The primary choice is readable instead of sharing a line with option two."""
    result = CliRunner().invoke(menu_command, input="1\n", color=True)
    plain_output = click.unstyle(result.output)

    assert result.exit_code == 0
    assert "How do you want to find the article?" in plain_output
    assert "1. Search by author" in plain_output
    assert "2. Paste an article link or slug" in plain_output
    assert plain_output.index("2. Paste an article link or slug") < plain_output.index("Choice")
    assert "\x1b[96m" in result.output
    assert "\x1b[2m" not in result.output
    assert "selected=1" in plain_output


def test_repost_requires_explicit_approval() -> None:
    """Declining confirmation never sends a create request."""
    devto = FakeDevtoClient()
    opened_urls: list[str] = []

    def open_browser(url: str) -> bool:
        opened_urls.append(url)
        return True

    with patch("contentful_devto.cli.click.confirm", return_value=False):
        _repost(post(), configured(), devto, open_browser)

    assert devto.created_payload is None
    assert opened_urls == []


def test_repost_opens_new_draft_editor_after_approval() -> None:
    """Approved creation opens the DEV edit URL."""
    devto = FakeDevtoClient()
    opened_urls: list[str] = []

    def open_browser(url: str) -> bool:
        opened_urls.append(url)
        return True

    with patch("contentful_devto.cli.click.confirm", return_value=True):
        _repost(post(), configured(), devto, open_browser)

    assert devto.created_payload is not None
    assert devto.created_payload["published"] is False
    assert opened_urls == ["https://dev.to/temporalio/post/edit"]
