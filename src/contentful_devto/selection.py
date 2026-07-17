"""Input normalization and fuzzy author selection."""

from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from rapidfuzz import fuzz, process
from rapidfuzz.utils import default_process

from contentful_devto.models import Author


@dataclass(frozen=True, slots=True)
class AuthorMatch:
    """An author and their fuzzy search score."""

    author: Author
    score: float


def slug_from_input(value: str, base_url: str) -> str:
    """Reduce a pasted article URL or path to a Contentful slug.

    :param value: Full URL, path, or bare slug supplied by the user.
    :param base_url: Configured public blog base URL.
    :returns: Normalized Contentful slug.
    :raises ValueError: If no slug remains after normalization.
    """
    cleaned = value.strip()
    parsed_input = urlparse(cleaned if "://" in cleaned else f"https://placeholder.invalid/{cleaned.lstrip('/')}")
    path = unquote(parsed_input.path)
    base_path = urlparse(base_url).path.rstrip("/")
    if base_path and path == base_path:
        path = ""
    elif base_path and path.startswith(f"{base_path}/"):
        path = path[len(base_path) + 1 :]
    slug = path.strip("/")
    if not slug:
        raise ValueError("That link does not contain an article slug.")
    return slug


def fuzzy_authors(query: str, authors: list[Author], *, limit: int = 10, score_cutoff: float = 55) -> list[AuthorMatch]:
    """Return likely authors for a human-entered name.

    :param query: Partial or misspelled author name.
    :param authors: Eligible Contentful authors.
    :param limit: Maximum matches to return.
    :param score_cutoff: Minimum RapidFuzz score.
    :returns: Matches ordered by score, then name.
    """
    choices = {author.id: author.name for author in authors}
    extracted = process.extract(
        query,
        choices,
        scorer=fuzz.WRatio,
        processor=default_process,
        limit=limit,
        score_cutoff=score_cutoff,
    )
    by_id = {author.id: author for author in authors}
    matches = [AuthorMatch(author=by_id[author_id], score=float(score)) for _, score, author_id in extracted]
    return sorted(matches, key=lambda match: (-match.score, match.author.name.casefold()))
