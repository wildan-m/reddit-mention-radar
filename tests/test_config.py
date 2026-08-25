from datetime import datetime, timezone
from pathlib import Path

import pytest

from radar.config import ConfigError, clean_subreddit, load_config, parse_since


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_full_config(tmp_path):
    path = write_config(
        tmp_path,
        """
subreddits: [r/bicycling, /r/Bikepacking/, bicycling, " Velo "]
phrases: [pannier, "frame bag", pannier]
limits: {max_posts: 500, search_limit: 100, listing_limit: 300}
listings: [new, top]
time_filter: year
since: 2024-03-01
keep: top
include_nsfw: true
output_dir: data
""",
    )
    config = load_config(path)
    assert config.subreddits == ["bicycling", "Bikepacking", "Velo"]
    assert config.phrases == ["pannier", "frame bag"]
    assert (config.limits.max_posts, config.limits.search_limit, config.limits.listing_limit) == (500, 100, 300)
    assert config.listings == ["new", "top"]
    assert config.time_filter == "year"
    assert config.since == datetime(2024, 3, 1, tzinfo=timezone.utc)
    assert config.keep == "top"
    assert config.include_nsfw is True
    assert config.output_dir == Path("data")


def test_defaults(tmp_path):
    config = load_config(write_config(tmp_path, "subreddits: [bicycling]\nphrases: [pannier]\n"))
    assert config.limits.max_posts == 1000
    assert config.listings == ["new"]
    assert config.time_filter == "all"
    assert config.keep == "newest"
    assert config.since is None
    assert config.output_dir == Path("output")


@pytest.mark.parametrize(
    "text, message",
    [
        ("phrases: [pannier]\n", "subreddit"),
        ("subreddits: [bicycling]\n", "phrase"),
        ("subreddits: [bicycling]\nphrases: [pannier]\nlimits: {max_posts: 0}\n", "max_posts"),
        ("subreddits: [bicycling]\nphrases: [pannier]\ntime_filter: decade\n", "time_filter"),
        ("subreddits: [bicycling]\nphrases: [pannier]\nlistings: [controversial]\n", "listing"),
        ("subreddits: [bicycling]\nphrases: [pannier]\nkeep: oldest\n", "keep"),
        ("subreddits: [bicycling]\nphrases: [pannier]\nsince: soon\n", "since"),
        ("- just\n- a list\n", "mapping"),
    ],
)
def test_invalid_configs(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write_config(tmp_path, text))


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_clean_subreddit_keeps_leading_r_in_names():
    assert clean_subreddit("r/running") == "running"
    assert clean_subreddit("running") == "running"
    assert clean_subreddit("/R/Rides/") == "Rides"
    with pytest.raises(ConfigError):
        clean_subreddit("r/")


def test_parse_since_accepts_datetime_strings_and_none():
    assert parse_since(None) is None
    assert parse_since("") is None
    assert parse_since("2024-05-01T10:00:00+02:00") == datetime(2024, 5, 1, 8, 0, tzinfo=timezone.utc)
    with pytest.raises(ConfigError):
        parse_since(12345)
