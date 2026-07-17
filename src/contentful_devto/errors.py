"""User-facing application errors."""


class CrosspostError(RuntimeError):
    """Raised for an expected Contentful or DEV workflow failure."""
