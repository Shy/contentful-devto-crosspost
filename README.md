# Contentful to DEV CLI

A small local CLI for finding published Contentful blog posts and creating drafts under the Temporal organization on DEV.

The local CLI lives on `main`. The former Contentful sidebar application is preserved on the `contentful` branch.

## What it does

- Reads configuration only from `.env` and the process environment. It never prompts for missing credentials.
- Queries published entries from Contentful's `master` environment by default.
- Finds authors from the `BlogPost.authorsCollection` relationship and the legacy `BlogPost.person` relationship.
- Includes only authors attached to at least one published post.
- Supports fuzzy author-name search and lists that author's posts newest first.
- Accepts a Temporal blog URL, path, or bare Contentful slug directly.
- Verifies the DEV API key and Temporal organization membership.
- Checks the user's DEV posts and published Temporal organization posts for duplicate canonical URLs.
- Preserves the former extension's Markdown normalization, tags, cover image sizing, canonical URL, and seven-day schedule.
- Shows a full summary and requires explicit approval before creating anything.
- Always creates an unpublished DEV draft, then opens its edit page in the default browser.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- `curl` (included with macOS and current Windows releases)
- Python 3.12 or newer (managed automatically by `uv` when needed)
- A Contentful Content Delivery API key for the target space
- A DEV API key for an account that belongs to the Temporal DEV organization

## Setup

Copy the example configuration and fill in the three required values:

```bash
cp .env.example .env
```

Required:

```dotenv
CONTENTFUL_SPACE_ID=your-space-id
CONTENTFUL_DELIVERY_TOKEN=your-cda-key
DEVTO_API_KEY=your-personal-dev-key
```

The CLI exits with an exact list of missing variables instead of prompting for credentials.

## Run

Start the guided flow:

```bash
uv run contentful-devto
```

The CLI asks whether to search by author or paste a URL/slug. Author search accepts misspellings and always asks the user to choose from likely matches.

Skip directly to an article:

```bash
uv run contentful-devto --url https://temporal.io/blog/my-post
```

The `--url` value may also be a path or a bare slug. Query strings, fragments, the configured blog base URL, and surrounding slashes are removed automatically.

## Configuration

These values have Temporal defaults and can all be overridden in `.env`:

```dotenv
CONTENTFUL_ENVIRONMENT_ID=master
CONTENTFUL_CONTENT_TYPE_ID=blogPost
SITE_BLOG_BASE_URL=https://temporal.io/blog
DEVTO_ORG_USERNAME=temporalio
DEVTO_ORG_ID=3146
DEVTO_FORCED_FIRST_TAG=temporal
DEVTO_PUBLISH_DELAY_DAYS=7
```

Real environment variables override matching values in `.env`.

The configured content type must expose the current Temporal `blogPost` GraphQL fields: `title`, `slug`, `publishDate`, `content`, `metaDescription`, `tags`, `category`, `socialCard`, `featureImage`, `authorsCollection`, and the legacy `person` relationship.

## Safety behavior

Before creating a draft, the CLI prints:

- title and authors
- original Contentful publish date
- canonical URL
- authenticated DEV account and target organization
- scheduled DEV date
- normalized DEV tags
- any Markdown conversion warnings

Confirmation defaults to **No**. The outgoing request enforces `published: false` and the configured organization ID even if an internal caller supplies different values.

## Development

```bash
uv sync
just check
```

`just check` runs Ruff linting and formatting verification, strict mypy, and pytest.

## License

MIT. See [LICENSE](LICENSE).
