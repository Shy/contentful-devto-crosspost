"""Environment-backed application configuration."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

REQUIRED_VARIABLES = (
    "CONTENTFUL_SPACE_ID",
    "CONTENTFUL_DELIVERY_TOKEN",
    "DEVTO_API_KEY",
)


class ConfigError(ValueError):
    """Raised when `.env` configuration is missing or invalid."""

    def __init__(self, message: str, *, missing: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.missing = missing


@dataclass(frozen=True, slots=True)
class Config:
    """Validated Contentful and DEV settings."""

    contentful_space_id: str
    contentful_delivery_token: str
    devto_api_key: str
    devto_org_id: int
    contentful_environment_id: str = "master"
    contentful_content_type_id: str = "blogPost"
    site_blog_base_url: str = "https://temporal.io/blog"
    devto_org_username: str = "temporalio"
    forced_first_tag: str = "temporal"
    publish_delay_days: int = 7

    @classmethod
    def from_mapping(cls, values: Mapping[str, str | None]) -> "Config":
        """Create configuration from environment-style key/value pairs.

        :param values: Environment variable names and values.
        :returns: Validated configuration.
        :raises ConfigError: If required values are absent or invalid.
        """
        missing = tuple(name for name in REQUIRED_VARIABLES if not _value(values, name))
        if missing:
            names = ", ".join(missing)
            raise ConfigError(
                f"Missing required .env variables: {names}. Add them to .env and try again.",
                missing=missing,
            )

        organization_id = _positive_int(_value(values, "DEVTO_ORG_ID") or "3146", "DEVTO_ORG_ID")
        publish_delay = _nonnegative_int(_value(values, "DEVTO_PUBLISH_DELAY_DAYS") or "7")
        base_url = _value(values, "SITE_BLOG_BASE_URL") or "https://temporal.io/blog"
        parsed_base = urlparse(base_url)
        if parsed_base.scheme != "https" or not parsed_base.netloc:
            raise ConfigError("SITE_BLOG_BASE_URL must be a valid HTTPS URL.")

        return cls(
            contentful_space_id=_required(values, "CONTENTFUL_SPACE_ID"),
            contentful_delivery_token=_required(values, "CONTENTFUL_DELIVERY_TOKEN"),
            devto_api_key=_required(values, "DEVTO_API_KEY"),
            devto_org_id=organization_id,
            contentful_environment_id=_value(values, "CONTENTFUL_ENVIRONMENT_ID") or "master",
            contentful_content_type_id=_value(values, "CONTENTFUL_CONTENT_TYPE_ID") or "blogPost",
            site_blog_base_url=base_url.rstrip("/"),
            devto_org_username=_value(values, "DEVTO_ORG_USERNAME") or "temporalio",
            forced_first_tag=_value(values, "DEVTO_FORCED_FIRST_TAG") or "temporal",
            publish_delay_days=publish_delay,
        )


def load_config(path: Path = Path(".env")) -> Config:
    """Load `.env`, allowing real environment variables to override it.

    :param path: Dotenv file to read.
    :returns: Validated application configuration.
    """
    file_values = dotenv_values(path)
    combined: dict[str, str | None] = dict(file_values)
    combined.update(os.environ)
    return Config.from_mapping(combined)


def _value(values: Mapping[str, str | None], name: str) -> str:
    raw = values.get(name)
    return raw.strip() if raw else ""


def _required(values: Mapping[str, str | None], name: str) -> str:
    value = _value(values, name)
    if not value:
        raise ConfigError(f"Missing required .env variable: {name}.", missing=(name,))
    return value


def _positive_int(value: str, name: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise ConfigError(f"{name} must be a positive integer.") from error
    if parsed <= 0:
        raise ConfigError(f"{name} must be a positive integer.")
    return parsed


def _nonnegative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise ConfigError("DEVTO_PUBLISH_DELAY_DAYS must be zero or greater.") from error
    if parsed < 0:
        raise ConfigError("DEVTO_PUBLISH_DELAY_DAYS must be zero or greater.")
    return parsed
