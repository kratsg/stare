"""Shared utilities for the stare CLI."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from rich.console import Console
from rich.json import JSON
from rich.panel import Panel

from stare.auth import TokenManager
from stare.client import Glance
from stare.exceptions import ResponseParseError, StareError
from stare.settings import StareSettings

if TYPE_CHECKING:
    from collections.abc import Iterable

    from stare.models import Person

console = Console()
err_console = Console(stderr=True)


def sizeof_fmt(num: float, suffix: str = "B") -> str:
    """Format a byte count as a human-readable string (e.g. 1.0KiB)."""
    for unit in ("", "Ki", "Mi", "Gi", "Ti", "Pi", "Ei", "Zi"):
        if abs(num) < 1024.0:
            return f"{num:3.1f}{unit}{suffix}"
        num /= 1024.0
    return f"{num:.1f}Yi{suffix}"


def format_people(people: Iterable[Person]) -> str:
    """Join people as "First Last, First Last", skipping missing name parts."""
    names = (
        " ".join(part for part in (p.first_name, p.last_name) if part) for p in people
    )
    return ", ".join(name for name in names if name)


def handle_error(exc: StareError) -> None:
    """Print a StareError to stderr.

    For ResponseParseError, render one rich.json.JSON panel per enriched
    detail (titled with the failing location and parent-object context), and
    additionally render the full raw API response when it was attached
    (i.e. the caller passed verbose=True to model_validate).
    """
    err_console.print(f"[red]Error:[/red] {exc}")
    if not isinstance(exc, ResponseParseError):
        return
    for i, detail in enumerate(exc.details, 1):
        if detail.snippet is None:
            continue
        title = f"{i}. {detail.loc_str}"
        if detail.context:
            title = f"{title} — {detail.context}"
        err_console.print(
            Panel(
                JSON(json.dumps(detail.snippet, default=str)),
                title=f"[yellow]{title}[/yellow]",
                border_style="yellow",
            )
        )
    if exc.raw_data is not None:
        err_console.print(
            Panel(
                JSON(json.dumps(exc.raw_data, default=str)),
                title="[yellow]Raw API Response[/yellow]",
                border_style="yellow",
            )
        )


def configure_verbose_logging() -> None:
    """Enable DEBUG-level request/response logging for httpx and httpcore."""
    logging.basicConfig(level=logging.DEBUG)
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.DEBUG)


def make_settings() -> StareSettings:
    """Build a StareSettings instance, enabling verbose logging if requested."""
    settings = StareSettings()
    if settings.verbose:
        configure_verbose_logging()
    return settings


def make_token_manager() -> TokenManager:
    """Build a TokenManager from the current settings."""
    return TokenManager(make_settings())


def make_glance(no_cache: bool = False) -> Glance:
    """Build a Glance client, optionally bypassing the HTTP cache."""
    settings = make_settings()
    if no_cache:
        settings = settings.model_copy(update={"cache_enabled": False})
    return Glance(settings=settings)
