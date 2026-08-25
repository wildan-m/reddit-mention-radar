import types
from datetime import datetime, timezone

import prawcore
import pytest

from radar.collector import Collector, Post, build_reddit, trim_posts
from radar.config import Limits

from .conftest import FakeReddit, FakeSubreddit, make_submission


def response(status: int) -> types.SimpleNamespace:
    return types.SimpleNamespace(status_code=status)


def test_search_and_listing_results_are_deduplicated(base_config):
    shared = make_submission("a1", "Which pannier for commuting?")
    listing_only = make_submission("a2", "Frame bag review after 2000 km", subreddit="bicycling")
    fuzzy = make_submission("a3", "Panning shots from the ride")  # returned by search, no real match
    bikepacking = make_submission("b1", "Handlebar bag vs frame bag", subreddit="bikepacking")
    reddit = FakeReddit(
        {
            "bicycling": FakeSubreddit(
                "bicycling",
                search_results={"pannier": [shared, fuzzy]},
                listings={"new": [shared, listing_only]},
            ),
            "bikepacking": FakeSubreddit("bikepacking", search_results={"frame bag": [bikepacking]}),
        }
    )

    posts = Collector(reddit, base_config).collect()

    by_id = {post.id: post for post in posts}
    assert set(by_id) == {"a1", "a2", "b1"}
    assert by_id["a1"].found_via == "search:pannier"
    assert by_id["a1"].matched_phrases == ["pannier"]
    assert by_id["a2"].found_via == "listing:new"
    assert by_id["b1"].matched_phrases == ["frame bag", "handlebar bag"]
    assert by_id["b1"].subreddit == "bikepacking"
    assert by_id["a1"].permalink == "https://www.reddit.com/r/bicycling/comments/a1/slug/"


def test_search_calls_use_quoted_phrase_and_config_limits(base_config):
    sub = FakeSubreddit("bicycling")
    reddit = FakeReddit({"bicycling": sub, "bikepacking": FakeSubreddit("bikepacking")})
    base_config.limits = Limits(max_posts=10, search_limit=40, listing_limit=90)
    base_config.time_filter = "year"
    base_config.listings = ["new", "top"]

    Collector(reddit, base_config).collect()

    assert ("search", '"frame bag"', "new", "year", 40) in sub.calls
    assert ("new", 90) in sub.calls
    assert ("top", "year", 90) in sub.calls


def test_nsfw_since_and_deleted_author_handling(base_config):
    old = make_submission("o1", "Old pannier thread", created=datetime(2020, 1, 1, tzinfo=timezone.utc))
    nsfw = make_submission("n1", "Pannier pics", over_18=True)
    deleted = make_submission("d1", "Pannier rack fit", author=None, flair=None)
    reddit = FakeReddit(
        {
            "bicycling": FakeSubreddit("bicycling", search_results={"pannier": [old, nsfw, deleted]}),
            "bikepacking": FakeSubreddit("bikepacking"),
        }
    )
    base_config.since = datetime(2023, 1, 1, tzinfo=timezone.utc)

    posts = Collector(reddit, base_config).collect()

    assert [post.id for post in posts] == ["d1"]
    assert posts[0].author == "[deleted]"
    assert posts[0].flair == ""

    base_config.include_nsfw = True
    posts = Collector(reddit, base_config).collect()
    assert {post.id for post in posts} == {"n1", "d1"}


def test_forbidden_subreddit_is_skipped(base_config, caplog):
    reddit = FakeReddit(
        {
            "bicycling": FakeSubreddit("bicycling", errors=[prawcore.exceptions.Forbidden(response(403))]),
            "bikepacking": FakeSubreddit(
                "bikepacking", search_results={"pannier": [make_submission("b1", "Pannier setup", subreddit="bikepacking")]}
            ),
        }
    )

    with caplog.at_level("WARNING"):
        posts = Collector(reddit, base_config).collect()

    assert [post.id for post in posts] == ["b1"]
    assert "skipping r/bicycling: Forbidden" in caplog.text


def test_transient_errors_are_retried_with_backoff(base_config):
    sleeps = []
    sub = FakeSubreddit(
        "bicycling",
        search_results={"pannier": [make_submission("a1", "Pannier question")]},
        errors=[
            prawcore.exceptions.ServerError(response(502)),
            prawcore.exceptions.RequestException(ConnectionError("reset"), (), {}),
        ],
    )
    reddit = FakeReddit({"bicycling": sub, "bikepacking": FakeSubreddit("bikepacking")})

    posts = Collector(reddit, base_config, backoff_seconds=2.0, sleep=sleeps.append).collect()

    assert [post.id for post in posts] == ["a1"]
    assert sleeps == [2.0, 4.0]


def test_persistent_server_error_is_raised(base_config):
    sub = FakeSubreddit("bicycling", errors=[prawcore.exceptions.ServerError(response(503))] * 3)
    reddit = FakeReddit({"bicycling": sub, "bikepacking": FakeSubreddit("bikepacking")})

    with pytest.raises(prawcore.exceptions.ServerError):
        Collector(reddit, base_config, sleep=lambda _: None).collect()


def test_global_cap_keeps_newest_by_default(base_config):
    submissions = [
        make_submission(f"p{i}", f"Pannier number {i}", created=datetime(2024, 1, i + 1, tzinfo=timezone.utc), score=i)
        for i in range(5)
    ]
    reddit = FakeReddit(
        {
            "bicycling": FakeSubreddit("bicycling", search_results={"pannier": submissions}),
            "bikepacking": FakeSubreddit("bikepacking"),
        }
    )
    base_config.limits = Limits(max_posts=2)

    collector = Collector(reddit, base_config)
    posts = collector.collect()

    assert [post.id for post in posts] == ["p4", "p3"]
    assert collector.dropped_by_cap == 3


def test_trim_posts_top_mode_orders_kept_posts_newest_first():
    posts = [
        Post("x", "s", "t", "", "a", "2024-01-01T00:00:00+00:00", 5, 0.5, 0, "", "", "", True, False),
        Post("y", "s", "t", "", "a", "2024-01-03T00:00:00+00:00", 50, 0.5, 0, "", "", "", True, False),
        Post("z", "s", "t", "", "a", "2024-01-02T00:00:00+00:00", 20, 0.5, 0, "", "", "", True, False),
    ]
    assert [post.id for post in trim_posts(posts, 2, "top")] == ["y", "z"]
    assert [post.id for post in trim_posts(posts, 2, "newest")] == ["y", "z"]
    assert [post.id for post in trim_posts(posts, 10, "top")] == ["y", "z", "x"]


def test_post_row_round_trip():
    post = Post("x", "s", "Title | pipe", "body\nline", "a", "2024-01-01T00:00:00+00:00", 5, 0.5, 1, "p", "u", "f", True, False, ["pannier", "frame bag"], "search:pannier")
    row = post.to_row()
    assert row["matched_phrases"] == "pannier|frame bag"
    assert Post.from_dict(post.to_dict()) == post
    assert post.created_at.year == 2024


def test_build_reddit_requires_credentials(monkeypatch):
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="REDDIT_CLIENT_ID"):
        build_reddit()


def test_build_reddit_is_read_only(monkeypatch):
    monkeypatch.setenv("REDDIT_CLIENT_ID", "id")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "secret")
    monkeypatch.setenv("REDDIT_USER_AGENT", "radar tests")
    reddit = build_reddit()
    assert reddit.read_only is True
    assert reddit.config.user_agent == "radar tests"
