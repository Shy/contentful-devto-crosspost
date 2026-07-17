"""Read published blog posts from Contentful's GraphQL CDA."""

import re
from collections.abc import Iterator
from typing import cast

import httpx

from contentful_devto.config import Config
from contentful_devto.errors import CrosspostError
from contentful_devto.models import Author, BlogPost

type JsonValue = None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]
PAGE_SIZE = 100

SUMMARY_FIELDS = """
  sys { id }
  title
  slug
  publishDate
  authorsCollection(limit: 20) { items { sys { id } name slug } }
  person { sys { id } name slug }
"""

DETAIL_FIELDS = f"""
  {SUMMARY_FIELDS}
  content
  metaDescription
  tags
  category
  socialCard {{ url }}
  featureImage {{ url }}
"""


class ContentfulClient:
    """A synchronous Contentful GraphQL delivery client."""

    def __init__(self, config: Config, client: httpx.Client | None = None) -> None:
        """Initialize the client.

        :param config: Validated application configuration.
        :param client: Optional HTTP client for tests or connection reuse.
        """
        self._config = config
        self._client = client or httpx.Client(timeout=30)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", config.contentful_content_type_id):
            raise CrosspostError("CONTENTFUL_CONTENT_TYPE_ID is not a valid Contentful GraphQL field name.")
        self._collection = f"{config.contentful_content_type_id}Collection"

    def list_published_posts(self) -> list[BlogPost]:
        """Return all published posts newest first.

        :returns: Published posts with author relationships and summary metadata.
        """
        posts: list[BlogPost] = []
        skip = 0
        while True:
            query = f"""
              query PublishedPosts($skip: Int!, $limit: Int!) {{
                result: {self._collection}(skip: $skip, limit: $limit, order: [publishDate_DESC]) {{
                  total
                  items {{ {SUMMARY_FIELDS} }}
                }}
              }}
            """
            data = self._query(query, {"skip": skip, "limit": PAGE_SIZE})
            result = _record(_record(data.get("data")).get("result"))
            items = _list(result.get("items"))
            posts.extend(_parse_post(item, detailed=False) for item in items)
            skip += len(items)
            total = _integer(result.get("total"))
            if not items or skip >= total:
                break
        return posts

    def get_published_post(self, slug: str) -> BlogPost:
        """Fetch one published post by exact slug.

        :param slug: Contentful blog post slug.
        :returns: The matching published post.
        :raises CrosspostError: If no published post has the slug.
        """
        query = f"""
          query PublishedPost($slug: String!) {{
            result: {self._collection}(limit: 1, where: {{ slug: $slug }}) {{
              items {{ {DETAIL_FIELDS} }}
            }}
          }}
        """
        data = self._query(query, {"slug": slug})
        result = _record(_record(data.get("data")).get("result"))
        items = _list(result.get("items"))
        if not items:
            raise CrosspostError(f'No published Contentful post found for slug "{slug}".')
        return _parse_post(items[0], detailed=True)

    def _query(self, query: str, variables: dict[str, JsonValue]) -> dict[str, JsonValue]:
        endpoint = (
            "https://graphql.contentful.com/content/v1/spaces/"
            f"{self._config.contentful_space_id}/environments/{self._config.contentful_environment_id}"
        )
        try:
            response = self._client.post(
                endpoint,
                headers={"authorization": f"Bearer {self._config.contentful_delivery_token}"},
                json={"query": query, "variables": variables},
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise CrosspostError(f"Contentful returned HTTP {error.response.status_code}.") from error
        except httpx.HTTPError as error:
            raise CrosspostError(f"Could not reach Contentful: {error}") from error
        payload = cast(JsonValue, response.json())
        root = _record(payload)
        errors = _list(root.get("errors"))
        if errors:
            messages = [str(_record(item).get("message") or "Unknown GraphQL error") for item in errors]
            raise CrosspostError(f"Contentful query failed: {'; '.join(messages)}")
        return root


def eligible_authors(posts: list[BlogPost]) -> list[Author]:
    """Return unique authors who have at least one published post.

    :param posts: Published Contentful posts.
    :returns: Authors sorted alphabetically.
    """
    authors = {author.id: author for post in posts for author in post.authors}
    return sorted(authors.values(), key=lambda author: author.name.casefold())


def posts_for_author(posts: list[BlogPost], author_id: str) -> list[BlogPost]:
    """Filter published posts for a selected author.

    :param posts: Published Contentful posts.
    :param author_id: Contentful Person entry ID.
    :returns: Matching posts newest first.
    """
    return sorted(
        (post for post in posts if any(author.id == author_id for author in post.authors)),
        key=lambda post: post.publish_date,
        reverse=True,
    )


def _parse_post(value: JsonValue, *, detailed: bool) -> BlogPost:
    item = _record(value)
    sys = _record(item.get("sys"))
    authors = tuple(_authors(item))
    return BlogPost(
        id=_string(sys.get("id")),
        title=_string(item.get("title")),
        slug=_string(item.get("slug")),
        publish_date=_string(item.get("publishDate")),
        authors=authors,
        body_markdown=_string(item.get("content")) if detailed else "",
        description=_optional_string(item.get("metaDescription")),
        tags=tuple(_string(tag) for tag in _list(item.get("tags")) if _string(tag)),
        category=_optional_string(item.get("category")),
        cover_image_primary_url=_asset_url(item.get("socialCard")),
        cover_image_fallback_url=_asset_url(item.get("featureImage")),
    )


def _authors(item: dict[str, JsonValue]) -> Iterator[Author]:
    seen: set[str] = set()
    collection = _record(item.get("authorsCollection"))
    candidates = [*_list(collection.get("items")), item.get("person")]
    for candidate in candidates:
        person = _record(candidate)
        person_id = _string(_record(person.get("sys")).get("id"))
        name = _string(person.get("name"))
        if person_id and name and person_id not in seen:
            seen.add(person_id)
            yield Author(id=person_id, name=name, slug=_string(person.get("slug")))


def _asset_url(value: JsonValue) -> str | None:
    return _optional_string(_record(value).get("url"))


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
