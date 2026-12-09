"""Skynet: India-first market intelligence platform (Phase 0 foundation)."""

from importlib.metadata import version

__all__ = ["__version__"]

# Single source of truth is [project].version in pyproject.toml.
__version__: str = version("skynet")
