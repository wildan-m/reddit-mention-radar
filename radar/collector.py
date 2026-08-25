"""Collection of subreddit posts through the Reddit API (PRAW)."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

import praw
import prawcore

from .config import RadarConfig
from .matching import PhraseMatcher

log = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "reddit-mention-radar/1.0"

# A private, banned or misspelled subreddit: log it and move on.
SKIPPABLE_ERRORS = (
    prawcore.exceptions.Forbidden,
    prawcore.exceptions.NotFound,
    prawcore.exceptions.Redirect,
)
# Transient failures worth a second and third attempt.
RETRYABLE_ERRORS = (
    prawcore.exceptions.ServerError,
    prawcore.exceptions.RequestException,
    prawcore.exceptions.TooManyRequests,
)


@dataclass
class Post:
    """One matched submission, flattened to the fields the report needs."""

    id: str
    subreddit: str
    title: str
    body: str
    author: str
    created_utc: str
    score: int
    upvote_ratio: float
    num_comments: int
    permalink: str
    url: str
    flair: str
    is_self: bool
    over_18: bool
    matched_phrases: List[str] = field(default_factory=list)
    found_via: str = ""

    @property
    def created_at(self) -> datetime:
        return datetime.fromisoformat(self.created_utc)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_row(self) -> Dict[str, Any]:
        """Flat representation for CSV: phrases joined with "|"."""
        row = asdict(self)
        row["matched_phrases"] = "|".join(self.matched_phrases)
        return row

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Post":
        known = {f.name for f in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in known})


CSV_COLUMNS = [f.name for f in fields(Post)]


def build_reddit(user_agent: Optional[str] = None) -> praw.Reddit:
    """Create a read-only PRAW client from environment variables."""
    client_id = os.environ.get("REDDIT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("REDDIT_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET must be set (see .env.template)"
        )
    agent = (user_agent or os.environ.get("REDDIT_USER_AGENT") or DEFAULT_USER_AGENT).strip()
    reddit = praw.Reddit(client_id=client_id, client_secret=client_secret, user_agent=agent)
    reddit.read_only = True
    return reddit


def trim_posts(posts: Iterable[Post], max_posts: int, keep: str = "newest") -> List[Post]:
    """Apply the global cap, keeping the newest or the highest scoring posts.

    The returned list is always ordered newest first so the CSV reads
    chronologically regardless of which posts survived the cap.
    """
    ordered = list(posts)
    if keep == "top":
        ordered.sort(key=lambda post: (post.score, post.created_utc), reverse=True)
    else:
        ordered.sort(key=lambda post: post.created_utc, reverse=True)
    kept = ordered[:max_posts]
    kept.sort(key=lambda post: post.created_utc, reverse=True)
    return kept


class Collector:
    """Runs phrase searches and listing scans over every configured subreddit."""

    def __init__(
        self,
        reddit: Any,
        config: RadarConfig,
        matcher: Optional[PhraseMatcher] = None,
        max_attempts: int = 3,
        backoff_seconds: float = 5.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.reddit = reddit
        self.config = config
        self.matcher = matcher or PhraseMatcher(config.phrases)
        self.max_attempts = max(1, max_attempts)
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep
        self.dropped_by_cap = 0

    def collect(self) -> List[Post]:
        """Collect matched posts from all subreddits and apply the global cap."""
        found: Dict[str, Post] = {}
        for name in self.config.subreddits:
            try:
                self._collect_subreddit(name, found)
            except SKIPPABLE_ERRORS as exc:
                log.warning("skipping r/%s: %s", name, exc.__class__.__name__)
        posts = trim_posts(found.values(), self.config.limits.max_posts, self.config.keep)
        self.dropped_by_cap = len(found) - len(posts)
        if self.dropped_by_cap:
            log.info(
                "%d posts matched, keeping the %s %d (max_posts)",
                len(found),
                "highest scoring" if self.config.keep == "top" else "newest",
                len(posts),
            )
        else:
            log.info("%d posts matched in total", len(posts))
        return posts

    def _collect_subreddit(self, name: str, found: Dict[str, Post]) -> None:
        subreddit = self.reddit.subreddit(name)
        before = len(found)

        for phrase in self.matcher.phrases:
            # Quoting makes Reddit treat the words as one phrase; the local
            # matcher then confirms the hit, so fuzzy search results that only
            # resemble the phrase are not kept.
            query = f'"{phrase}"'
            label = f"search:{phrase}"
            submissions = self._fetch(
                lambda: subreddit.search(
                    query,
                    sort="new",
                    time_filter=self.config.time_filter,
                    limit=self.config.limits.search_limit,
                ),
                f"r/{name} {label}",
            )
            added = self._absorb(submissions, name, label, found)
            log.info("r/%s search %r: %d results, %d new matches", name, phrase, len(submissions), added)

        for listing in self.config.listings:
            label = f"listing:{listing}"
            submissions = self._fetch(lambda: self._listing(subreddit, listing), f"r/{name} {label}")
            added = self._absorb(submissions, name, label, found)
            log.info("r/%s %s: %d scanned, %d new matches", name, listing, len(submissions), added)

        log.info("r/%s done: %d matched posts", name, len(found) - before)

    def _listing(self, subreddit: Any, listing: str) -> Iterable[Any]:
        limit = self.config.limits.listing_limit
        if listing == "top":
            return subreddit.top(time_filter=self.config.time_filter, limit=limit)
        return getattr(subreddit, listing)(limit=limit)

    def _fetch(self, make_listing: Callable[[], Iterable[Any]], label: str) -> List[Any]:
        """Materialise a listing, retrying transient API failures with backoff."""
        for attempt in range(1, self.max_attempts + 1):
            try:
                return list(make_listing())
            except RETRYABLE_ERRORS as exc:
                if attempt == self.max_attempts:
                    raise
                delay = self.backoff_seconds * (2 ** (attempt - 1))
                log.warning(
                    "%s failed (%s); retry %d of %d in %.0fs",
                    label,
                    exc.__class__.__name__,
                    attempt,
                    self.max_attempts - 1,
                    delay,
                )
                self.sleep(delay)
        return []

    def _absorb(self, submissions: Iterable[Any], subreddit: str, label: str, found: Dict[str, Post]) -> int:
        added = 0
        for submission in submissions:
            if submission.id in found:
                continue
            post = self._to_post(submission, subreddit, label)
            if post is None:
                continue
            found[post.id] = post
            added += 1
        return added

    def _to_post(self, submission: Any, subreddit: str, label: str) -> Optional[Post]:
        """Convert a PRAW submission to a Post, or None when it does not qualify."""
        if getattr(submission, "over_18", False) and not self.config.include_nsfw:
            return None
        created = datetime.fromtimestamp(float(submission.created_utc), tz=timezone.utc)
        if self.config.since is not None and created < self.config.since:
            return None
        title = submission.title or ""
        body = submission.selftext or ""
        matched = self.matcher.find(title, body)
        if not matched:
            return None
        author = submission.author
        return Post(
            id=submission.id,
            subreddit=subreddit,
            title=title,
            body=body,
            author=str(author) if author is not None else "[deleted]",
            created_utc=created.isoformat(),
            score=int(submission.score or 0),
            upvote_ratio=float(getattr(submission, "upvote_ratio", 0.0) or 0.0),
            num_comments=int(submission.num_comments or 0),
            permalink=f"https://www.reddit.com{submission.permalink}",
            url=submission.url or "",
            flair=getattr(submission, "link_flair_text", None) or "",
            is_self=bool(getattr(submission, "is_self", False)),
            over_18=bool(getattr(submission, "over_18", False)),
            matched_phrases=matched,
            found_via=label,
        )
