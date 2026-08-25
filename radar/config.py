"""Loading and validation of the YAML configuration file."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, List, Optional, Union

import yaml

VALID_TIME_FILTERS = ("hour", "day", "week", "month", "year", "all")
VALID_LISTINGS = ("new", "hot", "top", "rising")
VALID_KEEP = ("newest", "top")

_SUBREDDIT_PREFIX = re.compile(r"^/?r/", re.IGNORECASE)


class ConfigError(ValueError):
    """Raised when the configuration file is missing or invalid."""


@dataclass
class Limits:
    """Caps that bound how much is requested from Reddit and how much is kept."""

    max_posts: int = 1000
    search_limit: int = 250
    listing_limit: int = 1000


@dataclass
class RadarConfig:
    """Everything the collector and the report need to know."""

    subreddits: List[str]
    phrases: List[str]
    limits: Limits = field(default_factory=Limits)
    listings: List[str] = field(default_factory=lambda: ["new"])
    time_filter: str = "all"
    keep: str = "newest"
    include_nsfw: bool = False
    since: Optional[datetime] = None
    output_dir: Path = Path("output")

    def validate(self) -> None:
        if not self.subreddits:
            raise ConfigError("at least one subreddit is required")
        if not self.phrases:
            raise ConfigError("at least one phrase is required")
        for name in ("max_posts", "search_limit", "listing_limit"):
            value = getattr(self.limits, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ConfigError(f"limits.{name} must be a positive integer")
        if self.time_filter not in VALID_TIME_FILTERS:
            raise ConfigError(
                f"time_filter must be one of {', '.join(VALID_TIME_FILTERS)}, got {self.time_filter!r}"
            )
        unknown = [name for name in self.listings if name not in VALID_LISTINGS]
        if unknown:
            raise ConfigError(
                f"unknown listing(s) {', '.join(unknown)}; allowed: {', '.join(VALID_LISTINGS)}"
            )
        if self.keep not in VALID_KEEP:
            raise ConfigError(f"keep must be one of {', '.join(VALID_KEEP)}, got {self.keep!r}")


def clean_subreddit(name: Any) -> str:
    """Normalise "r/Name", "/r/Name/" and " Name " to "Name"."""
    cleaned = _SUBREDDIT_PREFIX.sub("", str(name).strip()).strip("/").strip()
    if not cleaned:
        raise ConfigError(f"invalid subreddit name: {name!r}")
    return cleaned


def parse_since(value: Any) -> Optional[datetime]:
    """Turn the optional "since" setting into a timezone-aware UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError as exc:
            raise ConfigError(f"since must be an ISO date or datetime, got {value!r}") from exc
    else:
        raise ConfigError(f"since must be an ISO date or datetime, got {value!r}")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _string_list(raw: Any, key: str) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        raise ConfigError(f"{key} must be a list")
    values: List[str] = []
    for item in raw:
        text = str(item).strip()
        if text and text not in values:
            values.append(text)
    return values


def load_config(path: Union[str, Path]) -> RadarConfig:
    """Read, normalise and validate the YAML file at path."""
    file_path = Path(path)
    if not file_path.is_file():
        raise ConfigError(f"config file not found: {file_path}")
    with file_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a mapping")

    limits_raw = raw.get("limits") or {}
    if not isinstance(limits_raw, dict):
        raise ConfigError("limits must be a mapping")
    limits = Limits(
        max_posts=limits_raw.get("max_posts", Limits.max_posts),
        search_limit=limits_raw.get("search_limit", Limits.search_limit),
        listing_limit=limits_raw.get("listing_limit", Limits.listing_limit),
    )

    subreddits: List[str] = []
    for name in _string_list(raw.get("subreddits"), "subreddits"):
        cleaned = clean_subreddit(name)
        if cleaned.lower() not in {s.lower() for s in subreddits}:
            subreddits.append(cleaned)

    config = RadarConfig(
        subreddits=subreddits,
        phrases=_string_list(raw.get("phrases"), "phrases"),
        limits=limits,
        listings=_string_list(raw.get("listings", ["new"]), "listings"),
        time_filter=str(raw.get("time_filter", "all")).strip().lower(),
        keep=str(raw.get("keep", "newest")).strip().lower(),
        include_nsfw=bool(raw.get("include_nsfw", False)),
        since=parse_since(raw.get("since")),
        output_dir=Path(str(raw.get("output_dir") or "output")),
    )
    config.validate()
    return config
