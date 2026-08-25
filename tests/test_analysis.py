from datetime import datetime, timezone

import pandas as pd

from radar import analysis
from radar.collector import Post
from radar.export import write_csv


def make_post(post_id, title, body, created, phrases, subreddit="bicycling", score=10, comments=3, flair="Gear"):
    return Post(
        id=post_id,
        subreddit=subreddit,
        title=title,
        body=body,
        author="rider",
        created_utc=created.isoformat(),
        score=score,
        upvote_ratio=0.9,
        num_comments=comments,
        permalink=f"https://www.reddit.com/r/{subreddit}/comments/{post_id}/",
        url="",
        flair=flair,
        is_self=True,
        over_18=False,
        matched_phrases=phrases,
        found_via="search:x",
    )


POSTS = [
    make_post("1", "Which pannier for wet commutes?", "Ortlieb or cheaper waterproof pannier?", datetime(2024, 1, 5, tzinfo=timezone.utc), ["pannier"], score=40, comments=12),
    make_post("2", "Frame bag and pannier combo", "Rear rack plus frame bag for touring", datetime(2024, 1, 20, tzinfo=timezone.utc), ["pannier", "frame bag"], subreddit="bikepacking", score=15, comments=4),
    make_post("3", "Handlebar bag review", "Waterproof roll top handlebar bag, very happy", datetime(2024, 3, 2, tzinfo=timezone.utc), ["handlebar bag"], subreddit="bikepacking", score=5, comments=1, flair=""),
    make_post("4", "Rack bag | with pipe in title", "Rear rack bag waterproof", datetime(2024, 4, 9, tzinfo=timezone.utc), ["rack bag"], score=1, comments=0, flair="Review"),
]


def frame():
    rows = [post.to_row() for post in POSTS]
    return analysis.prepare(pd.DataFrame(rows))


def test_prepare_types_and_derived_columns():
    df = frame()
    assert list(df["id"]) == ["4", "3", "2", "1"]  # newest first
    assert df["matched_phrases"].iloc[3] == ["pannier"]
    assert df["month"].iloc[3] == "2024-01"
    assert bool(df["is_question"].iloc[3]) is True
    assert bool(df["is_question"].iloc[1]) is False
    assert df["score"].dtype.kind == "i"


def test_overview_and_subreddit_breakdown():
    df = frame()
    stats = analysis.overview(df)
    assert stats["posts"] == 4
    assert stats["subreddits"] == 2
    assert stats["phrases"][0] == "pannier"
    assert stats["first_post"] == "2024-01-05"
    assert stats["last_post"] == "2024-04-09"
    assert stats["question_share_pct"] == 25.0

    subs = analysis.posts_per_subreddit(df)
    assert list(subs["subreddit"]) == ["bicycling", "bikepacking"]
    assert list(subs["posts"]) == [2, 2]
    assert subs["share_pct"].iloc[0] == 50.0


def test_phrase_counts_and_cooccurrence():
    df = frame()
    counts = analysis.phrase_counts(df)
    assert list(counts["phrase"]) == ["pannier", "frame bag", "handlebar bag", "rack bag"]
    assert list(counts["posts"]) == [2, 1, 1, 1]

    pairs = analysis.phrase_cooccurrence(df)
    assert pairs.to_dict("records") == [{"phrase_a": "frame bag", "phrase_b": "pannier", "posts": 1}]


def test_monthly_trend_fills_quiet_months():
    df = frame()
    monthly = analysis.monthly_trend(df, ["pannier", "frame bag", "handlebar bag", "rack bag", "top tube bag"])
    assert list(monthly["month"]) == ["2024-01", "2024-02", "2024-03", "2024-04"]
    assert list(monthly["posts"]) == [2, 0, 1, 1]
    assert list(monthly["pannier"]) == [2, 0, 0, 0]
    assert list(monthly["top tube bag"]) == [0, 0, 0, 0]

    yearly = analysis.yearly_trend(df)
    assert list(yearly["year"]) == [2024]
    assert list(yearly["posts"]) == [4]


def test_top_posts_terms_and_flair():
    df = frame()
    assert list(analysis.top_posts(df, "score", 2)["title"])[0].startswith("Which pannier")
    assert list(analysis.top_posts(df, "num_comments", 1)["num_comments"]) == [12]

    words = analysis.top_terms(df, 1, 5, exclude=["pannier", "frame", "bag", "handlebar", "rack"])
    assert words["term"].iloc[0] == "waterproof"
    assert "bag" not in set(words["term"])

    bigrams = analysis.top_terms(df, 2, 5, exclude=["bag"])
    assert "rear rack" in set(bigrams["term"])
    assert all("bag" not in term.split() for term in bigrams["term"])

    flair = analysis.flair_counts(df)
    assert flair.to_dict("records") == [{"flair": "Gear", "posts": 2}, {"flair": "Review", "posts": 1}]


def test_markdown_rendering_escapes_pipes_and_links():
    df = frame()
    report = analysis.build_report(df, ["pannier", "frame bag", "handlebar bag", "rack bag"])
    assert report.startswith("# Reddit Mention Radar report")
    for heading in ("## Overview", "## Posts per subreddit", "## Mentions per phrase", "## Posts per month", "## Most upvoted posts", "## Method"):
        assert heading in report
    assert "Rack bag \\| with pipe in title" in report
    assert "[Which pannier for wet commutes?](https://www.reddit.com/r/bicycling/comments/1/)" in report


def test_empty_frame_report():
    empty = analysis.prepare(pd.DataFrame(columns=["id"]))
    assert "No posts matched" in analysis.build_report(empty)
    assert analysis.phrase_counts(empty).empty
    assert analysis.monthly_trend(empty).empty


def test_csv_round_trip_and_bundle(tmp_path):
    csv_path = write_csv(POSTS, tmp_path / "posts.csv")
    df = analysis.load_posts(csv_path)
    assert len(df) == 4
    assert df["body"].iloc[3] == "Ortlieb or cheaper waterproof pannier?"
    assert df["matched_phrases"].iloc[2] == ["pannier", "frame bag"]

    report_path = analysis.write_report_bundle(df, tmp_path / "out", ["pannier", "frame bag"])
    assert report_path.is_file()
    tables = tmp_path / "out" / "tables"
    assert {p.name for p in tables.iterdir()} == {
        "overview.json", "subreddits.csv", "phrases.csv", "phrase_pairs.csv", "monthly.csv", "yearly.csv",
    }
