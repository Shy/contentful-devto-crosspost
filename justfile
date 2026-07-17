default:
    @just --list

check:
    UV_CACHE_DIR=.uv-cache uv run --no-sync ruff check .
    UV_CACHE_DIR=.uv-cache uv run --no-sync ruff format --check .
    UV_CACHE_DIR=.uv-cache uv run --no-sync mypy --strict .
    UV_CACHE_DIR=.uv-cache uv run --no-sync pytest

fmt:
    UV_CACHE_DIR=.uv-cache uv run --no-sync ruff format .
    UV_CACHE_DIR=.uv-cache uv run --no-sync ruff check --fix .

test:
    UV_CACHE_DIR=.uv-cache uv run --no-sync pytest
