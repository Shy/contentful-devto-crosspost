"""Domain models used by the crosspost workflow."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Author:
    """A Contentful Person attached to at least one blog post."""

    id: str
    name: str
    slug: str


@dataclass(frozen=True, slots=True)
class BlogPost:
    """A published Contentful blog post."""

    id: str
    title: str
    slug: str
    publish_date: str
    authors: tuple[Author, ...]
    body_markdown: str = ""
    description: str | None = None
    tags: tuple[str, ...] = ()
    category: str | None = None
    cover_image_primary_url: str | None = None
    cover_image_fallback_url: str | None = None


@dataclass(frozen=True, slots=True)
class DevArticle:
    """The DEV article fields needed by the CLI."""

    id: int
    url: str
    canonical_url: str | None
    published: bool

    @property
    def edit_url(self) -> str:
        """Return DEV's authenticated article-scoped editor URL."""
        return f"{self.url.rstrip('/')}/edit"


@dataclass(frozen=True, slots=True)
class DevUser:
    """The authenticated DEV user."""

    id: int
    username: str
    name: str | None
