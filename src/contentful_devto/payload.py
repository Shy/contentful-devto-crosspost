"""Convert Contentful Markdown and metadata into a DEV draft payload."""

import html
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from types import MappingProxyType
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

from contentful_devto.config import Config
from contentful_devto.models import BlogPost

MANAGED_FRONT_MATTER_KEYS = frozenset(
    {"title", "published", "tags", "date", "canonical_url", "cover_image", "description"}
)
CONTENTFUL_IMAGE_HOSTS = frozenset({"images.ctfassets.net", "images.contentful.com"})


@dataclass(frozen=True, slots=True)
class PayloadResult:
    """A DEV request body plus derived display metadata."""

    payload: MappingProxyType[str, object]
    canonical_url: str
    scheduled_date: str
    tags: tuple[str, ...]
    warnings: tuple[str, ...]


def build_payload(post: BlogPost, config: Config) -> PayloadResult:
    """Build the same draft-only payload as the former Contentful extension.

    :param post: Published Contentful post.
    :param config: Validated application configuration.
    :returns: DEV payload and normalization details.
    """
    missing = [
        field_name
        for field_name, value in (
            ("title", post.title),
            ("slug", post.slug),
            ("content", post.body_markdown),
            ("publishDate", post.publish_date),
        )
        if not value.strip()
    ]
    if missing:
        raise ValueError(f"Missing required Contentful fields: {', '.join(missing)}")

    canonical_url = f"{config.site_blog_base_url}/{post.slug.strip('/')}"
    scheduled_date = _scheduled_date(post.publish_date, config.publish_delay_days)
    tags = normalize_tags(config.forced_first_tag, list(post.tags), post.category)
    cover_image = _cover_image(post.cover_image_primary_url) or _cover_image(post.cover_image_fallback_url)
    description = _description(post.description, post.body_markdown)
    body, warnings = _normalize_body(post.body_markdown)
    markdown = _merge_front_matter(
        body,
        preserved_lines=_existing_front_matter(post.body_markdown),
        title=post.title.strip(),
        tags=tags,
        scheduled_date=scheduled_date,
        canonical_url=canonical_url,
        cover_image=cover_image,
        description=description,
    )
    payload: dict[str, object] = {
        "title": post.title.strip(),
        "body_markdown": markdown,
        "published": False,
        "canonical_url": canonical_url,
        "description": description,
        "tags": ", ".join(tags),
        "organization_id": config.devto_org_id,
    }
    if cover_image:
        payload["main_image"] = cover_image
    return PayloadResult(
        payload=MappingProxyType(payload),
        canonical_url=canonical_url,
        scheduled_date=scheduled_date,
        tags=tags,
        warnings=warnings,
    )


def normalize_tags(forced_first_tag: str, contentful_tags: list[str], category: str | None) -> tuple[str, ...]:
    """Normalize and cap tags according to DEV constraints.

    :param forced_first_tag: Tag that should be attempted first.
    :param contentful_tags: Tags stored on the Contentful post.
    :param category: Optional Contentful category.
    :returns: Up to four unique normalized tags.
    """
    normalized: list[str] = []
    for candidate in [forced_first_tag, *contentful_tags, category or ""]:
        tag = re.sub(r"[^a-z0-9]", "", candidate.lower())[:30]
        if tag and tag not in normalized and len(normalized) < 4:
            normalized.append(tag)
    return tuple(normalized)


def _scheduled_date(value: str, delay_days: int) -> str:
    stripped = value.strip()
    midnight_utc = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}T00:00(?::00(?:\.\d+)?)?(?:Z|\+00:00)", stripped))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", stripped) or midnight_utc:
        calendar_date = date.fromisoformat(stripped[:10]) + timedelta(days=delay_days)
        scheduled = datetime.combine(calendar_date, time(hour=10), ZoneInfo("America/New_York"))
    else:
        iso_value = stripped.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(iso_value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("America/New_York"))
        scheduled = parsed + timedelta(days=delay_days)
    return scheduled.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _cover_image(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    normalized = f"https:{value.strip()}" if value.strip().startswith("//") else value.strip()
    parsed = urlparse(normalized)
    if parsed.hostname not in CONTENTFUL_IMAGE_HOSTS:
        return normalized
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.update({"w": "1000", "h": "420", "fit": "fill"})
    return urlunparse(parsed._replace(query=urlencode(query)))


def _description(value: str | None, markdown: str) -> str:
    if value and value.strip():
        return re.sub(r"\s+", " ", value).strip()[:200]
    excerpt = re.sub(r"^---[\s\S]*?---", "", markdown)
    excerpt = re.sub(r"```[\s\S]*?```", "", excerpt)
    excerpt = re.sub(r"!\[[^]]*]\([^)]*\)", "", excerpt)
    excerpt = re.sub(r"\[([^]]+)]\([^)]*\)", r"\1", excerpt)
    excerpt = re.sub(r"[#>*_`~\-]", " ", excerpt)
    return re.sub(r"\s+", " ", excerpt).strip()[:200]


def _normalize_body(source: str) -> tuple[str, tuple[str, ...]]:
    body = _strip_front_matter(source)
    warnings: list[str] = []
    image_count = 0

    def replace_image(match: re.Match[str]) -> str:
        nonlocal image_count
        attributes = match.group(1)
        source_url = _html_attribute(attributes, "src")
        if source_url is None:
            warnings.append("Found an HTML image without a src attribute.")
            return ""
        image_count += 1
        alt = (_html_attribute(attributes, "alt") or "").replace("]", r"\]")
        return f"![{alt}]({_absolute_url(source_url)})"

    body = re.sub(r"<img\b([^>]*)>", replace_image, body, flags=re.IGNORECASE)
    body = re.sub(r"(!\[[^]]*]\()//", r"\1https://", body)
    table_count = 0

    def replace_table(match: re.Match[str]) -> str:
        nonlocal table_count
        table_count += 1
        table_html = match.group(0)
        text = re.sub(r"<br\s*/?>", "\n", table_html, flags=re.IGNORECASE)
        text = re.sub(r"</p>", "\n\n", text, flags=re.IGNORECASE)
        text = re.sub(r"<p\b[^>]*>", "", text, flags=re.IGNORECASE)
        text = re.sub(r"<strong\b[^>]*>", "**", text, flags=re.IGNORECASE)
        text = re.sub(r"</strong>", "**", text, flags=re.IGNORECASE)
        text = re.sub(r"<em\b[^>]*>", "_", text, flags=re.IGNORECASE)
        text = re.sub(r"</em>", "_", text, flags=re.IGNORECASE)
        text = re.sub(r"<li\b[^>]*>", "\n- ", text, flags=re.IGNORECASE)
        text = re.sub(r"</li>", "", text, flags=re.IGNORECASE)
        text = re.sub(r"</?(?:table|tbody|thead|tr|td|th|ul|ol)\b[^>]*>", "\n", text, flags=re.IGNORECASE)
        text = html.unescape(text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip() or "[Table omitted during DEV markdown conversion.]"
        return f"\n\n> {text.replace(chr(10), chr(10) + '> ')}\n\n"

    body = re.sub(r"<table\b[\s\S]*?</table>", replace_table, body, flags=re.IGNORECASE)
    body, caption_count = _collapse_caption_tables(body)
    if image_count:
        warnings.append(f"Converted {image_count} raw HTML image{'s' if image_count != 1 else ''} to Markdown.")
    if table_count:
        warnings.append(f"Converted {table_count} raw HTML table{'s' if table_count != 1 else ''} to Markdown text.")
    if caption_count:
        warnings.append(
            f"Converted {caption_count} image caption table{'s' if caption_count != 1 else ''} to Markdown captions."
        )
    remaining_html = re.findall(r"<(?!(?:https?://|/?br\b))[a-z][\s\S]*?>", body, flags=re.IGNORECASE)
    if remaining_html:
        plural = "s" if len(remaining_html) != 1 else ""
        warnings.append(f"Markdown still contains {len(remaining_html)} raw HTML tag{plural}; review in DEV.")
    return body.strip(), tuple(warnings)


def _strip_front_matter(source: str) -> str:
    match = re.match(r"^---\r?\n[\s\S]*?\r?\n---\r?\n?", source)
    return source[match.end() :] if match else source


def _existing_front_matter(source: str) -> list[str]:
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", source)
    if not match:
        return []
    preserved: list[str] = []
    for line in match.group(1).splitlines():
        key_match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:", line)
        key = key_match.group(1).lower() if key_match else None
        if (key and key not in MANAGED_FRONT_MATTER_KEYS) or (not key and line.strip()):
            preserved.append(line)
    return preserved


def _merge_front_matter(
    body: str,
    *,
    preserved_lines: list[str],
    title: str,
    tags: tuple[str, ...],
    scheduled_date: str,
    canonical_url: str,
    cover_image: str | None,
    description: str,
) -> str:
    lines = [
        "---",
        *preserved_lines,
        f"title: {_yaml_scalar(title)}",
        "published: false",
        f"tags: {', '.join(tags)}",
        f"date: {scheduled_date}",
        f"canonical_url: {_yaml_scalar(canonical_url)}",
    ]
    if cover_image:
        lines.append(f"cover_image: {_yaml_scalar(cover_image)}")
    lines.extend((f"description: {_yaml_scalar(description)}", "---", "", body, ""))
    return "\n".join(lines)


def _collapse_caption_tables(markdown: str) -> tuple[str, int]:
    lines = markdown.splitlines()
    output: list[str] = []
    caption_count = 0
    line_index = 0
    while line_index < len(lines):
        if not re.fullmatch(r"\s*\|.*\|\s*", lines[line_index]):
            output.append(lines[line_index])
            line_index += 1
            continue
        table_lines: list[str] = []
        while line_index < len(lines) and re.fullmatch(r"\s*\|.*\|\s*", lines[line_index]):
            table_lines.append(lines[line_index])
            line_index += 1
        caption = _caption_from_single_column_table(table_lines)
        if caption is None:
            output.extend(table_lines)
            continue
        output.append(f"_{caption.replace('_', r'\_')}_")
        caption_count += 1
    return "\n".join(output), caption_count


def _caption_from_single_column_table(lines: list[str]) -> str | None:
    rows = [[cell.replace(r"\|", "|").strip() for cell in line.strip()[1:-1].split("|")] for line in lines]
    if any(len(row) != 1 for row in rows):
        return None
    separator_index = next(
        (index for index, row in enumerate(rows) if all(re.fullmatch(r":?-{3,}:?", cell) for cell in row)),
        -1,
    )
    if separator_index < 1:
        return None
    if any(cell for row in rows[:separator_index] for cell in row):
        return None
    body_cells = [cell for row in rows[separator_index + 1 :] for cell in row if cell]
    return body_cells[0] if len(body_cells) == 1 else None


def _html_attribute(attributes: str, name: str) -> str | None:
    match = re.search(rf"{name}\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", attributes, flags=re.IGNORECASE)
    if not match:
        return None
    return next((group for group in match.groups() if group is not None), None)


def _absolute_url(value: str) -> str:
    return f"https:{value}" if value.startswith("//") else value


def _yaml_scalar(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
