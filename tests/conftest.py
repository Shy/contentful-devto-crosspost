"""Shared pytest fixtures."""

import pytest

from contentful_devto.config import Config


@pytest.fixture
def config() -> Config:
    """Return complete test configuration."""
    return Config.from_mapping(
        {
            "CONTENTFUL_SPACE_ID": "space",
            "CONTENTFUL_DELIVERY_TOKEN": "cda",
            "DEVTO_API_KEY": "dev-secret",
            "DEVTO_ORG_ID": "3146",
        }
    )
