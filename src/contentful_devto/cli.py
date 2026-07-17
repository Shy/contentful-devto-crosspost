"""Interactive CLI for reposting published Contentful articles to DEV."""

import webbrowser
from collections.abc import Callable
from typing import cast

import click
import httpx

from contentful_devto.config import Config, ConfigError, load_config
from contentful_devto.contentful import ContentfulClient, eligible_authors, posts_for_author
from contentful_devto.curl_http import CurlHttpClient
from contentful_devto.devto import DevtoClient
from contentful_devto.errors import CrosspostError
from contentful_devto.models import Author, BlogPost
from contentful_devto.payload import PayloadResult, build_payload
from contentful_devto.selection import fuzzy_authors, slug_from_input


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.option("article_input", "--url", help="A blog URL, path, or Contentful slug to repost directly.")
def main(article_input: str | None) -> None:
    """Find a published Contentful post and create a DEV draft."""
    try:
        click.secho("Contentful → DEV", fg="bright_cyan", bold=True)
        click.secho("Find a published article and create a reviewable DEV draft.\n", fg="bright_white")
        config = load_config()
        with httpx.Client(timeout=30) as http_client:
            contentful = ContentfulClient(config, http_client)
            selected_post = _find_post(contentful, config, article_input)
            detailed_post = (
                selected_post if selected_post.body_markdown else contentful.get_published_post(selected_post.slug)
            )
            _repost(detailed_post, config, DevtoClient(config, CurlHttpClient()), webbrowser.open)
    except (ConfigError, CrosspostError, ValueError) as error:
        raise click.ClickException(str(error)) from error


def _find_post(contentful: ContentfulClient, config: Config, article_input: str | None) -> BlogPost:
    if article_input:
        return contentful.get_published_post(slug_from_input(article_input, config.site_blog_base_url))

    mode = _prompt_discovery_mode()
    if mode == "2":
        supplied = click.prompt("Article link or slug", type=str)
        return contentful.get_published_post(slug_from_input(supplied, config.site_blog_base_url))
    return _select_by_author(contentful)


def _prompt_discovery_mode() -> str:
    click.secho("How do you want to find the article?", fg="bright_cyan", bold=True)
    click.echo(f"  {click.style('1.', fg='bright_green', bold=True)} Search by author")
    click.echo(f"  {click.style('2.', fg='bright_yellow', bold=True)} Paste an article link or slug")
    return cast(
        str,
        click.prompt(
            click.style("\nChoice", fg="bright_cyan", bold=True),
            type=click.Choice(("1", "2")),
            show_choices=False,
        ),
    )


def _select_by_author(contentful: ContentfulClient) -> BlogPost:
    click.secho("Loading published posts and authors...", fg="bright_cyan")
    posts = contentful.list_published_posts()
    authors = eligible_authors(posts)
    if not authors:
        raise CrosspostError("Contentful has no authors attached to published blog posts.")

    selected_author = _prompt_for_author(authors)
    matching_posts = posts_for_author(posts, selected_author.id)
    click.secho(f"\nPublished posts by {selected_author.name}", fg="bright_cyan", bold=True)
    for position, post in enumerate(matching_posts, start=1):
        date = post.publish_date[:10] if post.publish_date else "unknown date"
        click.echo(
            f"  {click.style(f'{position}.', fg='bright_green', bold=True)} {post.title} "
            f"{click.style(f'({date})', fg='bright_white')}"
        )
    selected_position = cast(
        int,
        click.prompt(
            "Choose an article",
            type=click.IntRange(1, len(matching_posts)),
        ),
    )
    return matching_posts[selected_position - 1]


def _prompt_for_author(authors: list[Author]) -> Author:
    while True:
        query = click.prompt("Author name", type=str)
        matches = fuzzy_authors(query, authors)
        if not matches:
            click.secho("No likely author found. Try a different spelling.", fg="bright_yellow", err=True)
            continue
        click.secho("\nMatching authors", fg="bright_cyan", bold=True)
        for position, match in enumerate(matches, start=1):
            click.echo(f"  {click.style(f'{position}.', fg='bright_green', bold=True)} {match.author.name}")
        selected_position = cast(
            int,
            click.prompt(
                "Choose an author",
                type=click.IntRange(1, len(matches)),
            ),
        )
        return matches[selected_position - 1].author


def _repost(
    post: BlogPost,
    config: Config,
    devto: DevtoClient,
    open_browser: Callable[[str], bool],
) -> None:
    click.secho("\nVerifying DEV account and checking for duplicates...", fg="bright_cyan", bold=True)
    user = devto.verify_user_and_membership()
    result = build_payload(post, config)
    duplicate = devto.find_duplicate(result.canonical_url)
    if duplicate:
        click.secho("An article with this canonical URL already exists.", fg="bright_yellow", bold=True)
        click.secho(duplicate.open_url, fg="bright_cyan", bold=True, underline=True)
        open_browser(duplicate.open_url)
        return

    _print_approval(post, result, config, user.username)
    confirmation = click.style(
        f"Create this DEV draft under @{config.devto_org_username}?",
        fg="bright_green",
        bold=True,
    )
    if not click.confirm(confirmation, default=False):
        click.secho("Cancelled. No DEV draft was created.", fg="bright_yellow")
        return

    article = devto.create_draft(dict(result.payload))
    edit_url = article.edit_url
    click.secho("✓ Draft created", fg="bright_green", bold=True)
    click.secho(edit_url, fg="bright_cyan", bold=True, underline=True)
    if not open_browser(edit_url):
        click.secho("The browser did not open automatically. Use the URL above.", fg="bright_yellow")


def _print_approval(post: BlogPost, result: PayloadResult, config: Config, username: str) -> None:
    authors = ", ".join(author.name for author in post.authors) or "Unknown"
    click.secho("\nDraft summary", fg="bright_magenta", bold=True)
    _summary_line("Title", post.title)
    _summary_line("Authors", authors)
    _summary_line("Original publish date", post.publish_date)
    _summary_line("Canonical URL", result.canonical_url)
    _summary_line("DEV account", f"@{username}")
    _summary_line("DEV organization", f"@{config.devto_org_username}")
    _summary_line("Scheduled DEV date", result.scheduled_date)
    _summary_line("Tags", ", ".join(result.tags))
    for warning in result.warnings:
        click.secho(f"  ⚠ Warning: {warning}", fg="bright_yellow", bold=True, err=True)


def _summary_line(label: str, value: str) -> None:
    click.echo(f"  {click.style(f'{label}:', fg='bright_white', bold=True)} {value}")


if __name__ == "__main__":
    main()
