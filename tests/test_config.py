"""Configuration tests."""

import pytest

from contentful_devto.config import Config, ConfigError


def test_config_reports_all_missing_required_variables() -> None:
    """Missing configuration identifies every required variable."""
    with pytest.raises(ConfigError) as caught:
        Config.from_mapping({})

    assert caught.value.missing == (
        "CONTENTFUL_SPACE_ID",
        "CONTENTFUL_DELIVERY_TOKEN",
        "DEVTO_API_KEY",
    )


def test_config_uses_settled_defaults() -> None:
    """Stable Contentful and Temporal values do not need repetition."""
    config = Config.from_mapping(
        {
            "CONTENTFUL_SPACE_ID": "space",
            "CONTENTFUL_DELIVERY_TOKEN": "cda",
            "DEVTO_API_KEY": "dev",
        }
    )

    assert config.contentful_environment_id == "master"
    assert config.contentful_content_type_id == "blogPost"
    assert config.site_blog_base_url == "https://temporal.io/blog"
    assert config.devto_org_username == "temporalio"
    assert config.devto_org_id == 3146
    assert config.publish_delay_days == 7
