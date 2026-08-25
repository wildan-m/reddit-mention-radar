"""Fakes that stand in for PRAW objects so the suite never touches the network."""

from __future__ import annotations

import types
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import pytest

from radar.config import Limits, RadarConfig


def make_submission(
    post_id: str,
    title: str,
    selftext: str = "",
    subreddit: str = "bicycling",
    created: Optional[datetime] = None,
    score: int = 10,
    num_comments: int = 2,
    over_18: bool = False,
    author: Optional[str] = "rider",
    flair: Optional[str] = "Gear",
    is_self: bool = True,
) -> types.SimpleNamespace:
    created = created or datetime(2024, 1, 15, tzinfo=timezone.utc)
    return types.SimpleNamespace(
        id=post_id,
        title=title,
        selftext=selftext,
        created_utc=created.timestamp(),
        score=score,
        upvote_ratio=0.9,
        num_comments=num_comments,
        permalink=f"/r/{subreddit}/comments/{post_id}/slug/",
        url=f"https://www.reddit.com/r/{subreddit}/comments/{post_id}/slug/",
        link_flair_text=flair,
        is_self=is_self,
        over_18=over_18,
        author=author,
    )


class FakeSubreddit:
    """Serves canned search results and listings; can fail a set number of times."""

    def __init__(
        self,
        name: str,
        search_results: Optional[Dict[str, List[Any]]] = None,
        listings: Optional[Dict[str, List[Any]]] = None,
        errors: Optional[List[Exception]] = None,
    ) -> None:
        self.display_name = name
        self.search_results = search_results or {}
        self.listings = listings or {}
        self.errors = list(errors or [])
        self.calls: List[tuple] = []

    def _maybe_fail(self) -> None:
        if self.errors:
            raise self.errors.pop(0)

    def search(self, query: str, sort: str = "relevance", time_filter: str = "all", limit: Optional[int] = None) -> Iterable[Any]:
        self.calls.append(("search", query, sort, time_filter, limit))
        self._maybe_fail()
        return iter(self.search_results.get(query.strip('"'), []))

    def new(self, limit: Optional[int] = None) -> Iterable[Any]:
        self.calls.append(("new", limit))
        self._maybe_fail()
        return iter(self.listings.get("new", []))

    def hot(self, limit: Optional[int] = None) -> Iterable[Any]:
        self.calls.append(("hot", limit))
        self._maybe_fail()
        return iter(self.listings.get("hot", []))

    def rising(self, limit: Optional[int] = None) -> Iterable[Any]:
        self.calls.append(("rising", limit))
        self._maybe_fail()
        return iter(self.listings.get("rising", []))

    def top(self, time_filter: str = "all", limit: Optional[int] = None) -> Iterable[Any]:
        self.calls.append(("top", time_filter, limit))
        self._maybe_fail()
        return iter(self.listings.get("top", []))


class FakeReddit:
    def __init__(self, subreddits: Dict[str, FakeSubreddit]) -> None:
        self.subreddits = subreddits

    def subreddit(self, name: str) -> FakeSubreddit:
        return self.subreddits[name]


@pytest.fixture
def base_config() -> RadarConfig:
    return RadarConfig(
        subreddits=["bicycling", "bikepacking"],
        phrases=["pannier", "frame bag", "handlebar bag"],
        limits=Limits(max_posts=1000, search_limit=250, listing_limit=1000),
        listings=["new"],
        time_filter="all",
        keep="newest",
        include_nsfw=False,
        since=None,
    )
