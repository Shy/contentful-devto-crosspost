"""Article and author selection tests."""

from contentful_devto.models import Author
from contentful_devto.selection import fuzzy_authors, slug_from_input


def test_slug_from_full_url_strips_user_noise() -> None:
    """A pasted blog URL is reduced to its Contentful slug."""
    assert (
        slug_from_input(
            "  https://temporal.io/blog/durable-execution/?utm_source=test#section  ",
            "https://temporal.io/blog",
        )
        == "durable-execution"
    )


def test_slug_from_input_accepts_a_bare_slug() -> None:
    """Repeat users can supply only the slug."""
    assert slug_from_input("/durable-execution/", "https://temporal.io/blog") == "durable-execution"


def test_fuzzy_authors_handles_typos_and_limits_results() -> None:
    """Fuzzy author search tolerates typos without silently selecting."""
    authors = [Author(id="mason", name="Mason Egger", slug="mason-egger")]

    matches = fuzzy_authors("masn eger", authors)

    assert [match.author.name for match in matches] == ["Mason Egger"]
    assert matches[0].score >= 55
