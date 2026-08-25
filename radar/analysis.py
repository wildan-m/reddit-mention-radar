"""Trend analysis over collected posts and Markdown report rendering."""

from __future__ import annotations

import json
import re
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Union

import pandas as pd

from .collector import CSV_COLUMNS

STOPWORDS = frozenset(
    """
    a about above after again against all also am an and any are as at be because been
    before being below between both but by can could did do does doing down during each
    few for from further get got had has have having he her here hers herself him himself
    his how i if in into is it its itself just know like ll me more most my myself no nor
    not now of off on once only or other our ours ourselves out over own re really s same
    she should so some still such than that the their theirs them themselves then there
    these they this those through to too under until up us ve very was we were what when
    where which while who whom why will with would you your yours yourself yourselves
    one two thing things anyone anything something someone everyone way well much many
    lot lots want wanted wants need needs going go goes went make makes made use used
    using im ive dont doesnt didnt cant wont isnt arent wasnt thats theres youre
    http https www com amp
    """.split()
)

# Titles that ask something: a question mark anywhere, or an opening word that
# usually starts a request for advice or a recommendation.
_QUESTION_RE = re.compile(
    r"\?|^\s*(?:what|which|any|anyone|how|is|are|does|do|should|can|could|would|"
    r"recommend\w*|looking for|advice|help|need|thoughts|opinions?|suggestions?|eli5)\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z][a-z']+")


def is_question(title: str) -> bool:
    """Heuristic: does this title ask for advice, a recommendation or an answer?"""
    return bool(_QUESTION_RE.search(title or ""))


def tokenize(text: str) -> List[str]:
    """Lowercase ASCII word tokens, three letters or longer, minus stopwords."""
    tokens = []
    for raw in _TOKEN_RE.findall((text or "").lower()):
        token = raw.strip("'")
        if len(token) >= 3 and token not in STOPWORDS:
            tokens.append(token)
    return tokens


def _split_phrases(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if item]
    return [item for item in str(value).split("|") if item]


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes")


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalise column types and add derived columns (month, year, is_question)."""
    df = frame.copy()
    for column in CSV_COLUMNS:
        if column not in df.columns:
            df[column] = ""
    df["created_utc"] = pd.to_datetime(df["created_utc"], utc=True, errors="coerce")
    df = df.dropna(subset=["created_utc"])
    df["matched_phrases"] = df["matched_phrases"].apply(_split_phrases)
    for column in ("score", "num_comments"):
        df[column] = pd.to_numeric(df[column], errors="coerce").fillna(0).astype(int)
    df["upvote_ratio"] = pd.to_numeric(df["upvote_ratio"], errors="coerce").fillna(0.0)
    for column in ("is_self", "over_18"):
        df[column] = df[column].apply(_to_bool)
    for column in ("id", "title", "body", "author", "flair", "subreddit", "permalink", "url", "found_via"):
        df[column] = df[column].fillna("").astype(str)
    df["month"] = df["created_utc"].dt.strftime("%Y-%m")
    df["year"] = df["created_utc"].dt.year
    df["is_question"] = df["title"].apply(is_question)
    return df.sort_values("created_utc", ascending=False).reset_index(drop=True)


def load_posts(path: Union[str, Path]) -> pd.DataFrame:
    """Read a posts.csv produced by the collector."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    return prepare(raw)


def all_phrases(df: pd.DataFrame) -> List[str]:
    """Every phrase that matched at least one post, most frequent first."""
    counter: Counter = Counter()
    for phrases in df["matched_phrases"]:
        counter.update(set(phrases))
    return [phrase for phrase, _ in counter.most_common()]


def overview(df: pd.DataFrame) -> Dict[str, Any]:
    if df.empty:
        return {"posts": 0}
    return {
        "posts": int(len(df)),
        "subreddits": int(df["subreddit"].nunique()),
        "phrases": all_phrases(df),
        "first_post": df["created_utc"].min().strftime("%Y-%m-%d"),
        "last_post": df["created_utc"].max().strftime("%Y-%m-%d"),
        "total_score": int(df["score"].sum()),
        "median_score": float(df["score"].median()),
        "total_comments": int(df["num_comments"].sum()),
        "median_comments": float(df["num_comments"].median()),
        "question_share_pct": round(float(df["is_question"].mean()) * 100, 1),
        "self_post_share_pct": round(float(df["is_self"].mean()) * 100, 1),
    }


def posts_per_subreddit(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["subreddit", "posts", "share_pct", "median_score", "avg_comments", "question_pct"])
    grouped = df.groupby("subreddit").agg(
        posts=("id", "count"),
        median_score=("score", "median"),
        avg_comments=("num_comments", "mean"),
        question_pct=("is_question", "mean"),
    )
    grouped["share_pct"] = grouped["posts"] / len(df) * 100
    grouped["question_pct"] = grouped["question_pct"] * 100
    grouped = grouped.reset_index().sort_values(["posts", "subreddit"], ascending=[False, True])
    return grouped[["subreddit", "posts", "share_pct", "median_score", "avg_comments", "question_pct"]].reset_index(drop=True)


def phrase_counts(df: pd.DataFrame) -> pd.DataFrame:
    """Posts per phrase. A post that mentions several phrases counts once for each."""
    columns = ["phrase", "posts", "share_pct", "median_score", "avg_comments"]
    if df.empty:
        return pd.DataFrame(columns=columns)
    exploded = df.explode("matched_phrases").dropna(subset=["matched_phrases"])
    exploded = exploded[exploded["matched_phrases"] != ""]
    grouped = exploded.groupby("matched_phrases").agg(
        posts=("id", "nunique"),
        median_score=("score", "median"),
        avg_comments=("num_comments", "mean"),
    )
    grouped["share_pct"] = grouped["posts"] / len(df) * 100
    grouped = grouped.reset_index().rename(columns={"matched_phrases": "phrase"})
    grouped = grouped.sort_values(["posts", "phrase"], ascending=[False, True])
    return grouped[columns].reset_index(drop=True)


def phrase_cooccurrence(df: pd.DataFrame) -> pd.DataFrame:
    """Pairs of phrases that appear together in the same post."""
    counter: Counter = Counter()
    for phrases in df["matched_phrases"]:
        for left, right in combinations(sorted(set(phrases)), 2):
            counter[(left, right)] += 1
    rows = [{"phrase_a": a, "phrase_b": b, "posts": n} for (a, b), n in counter.most_common()]
    return pd.DataFrame(rows, columns=["phrase_a", "phrase_b", "posts"])


def monthly_trend(df: pd.DataFrame, phrases: Optional[Sequence[str]] = None) -> pd.DataFrame:
    """Posts per calendar month, in total and per phrase, with quiet months kept as zero rows."""
    if df.empty:
        return pd.DataFrame(columns=["month", "posts"])
    first = df["created_utc"].min().strftime("%Y-%m")
    last = df["created_utc"].max().strftime("%Y-%m")
    months = pd.period_range(start=first, end=last, freq="M").strftime("%Y-%m")
    table = pd.DataFrame({"month": list(months)})
    totals = df.groupby("month")["id"].count()
    table["posts"] = table["month"].map(totals).fillna(0).astype(int)

    exploded = df.explode("matched_phrases").dropna(subset=["matched_phrases"])
    per_phrase = exploded.groupby(["month", "matched_phrases"])["id"].nunique().unstack(fill_value=0)
    for phrase in list(phrases) if phrases else all_phrases(df):
        if phrase in per_phrase.columns:
            table[phrase] = table["month"].map(per_phrase[phrase]).fillna(0).astype(int)
        else:
            table[phrase] = 0
    return table


def yearly_trend(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["year", "posts", "median_score", "avg_comments"])
    grouped = df.groupby("year").agg(
        posts=("id", "count"),
        median_score=("score", "median"),
        avg_comments=("num_comments", "mean"),
    )
    return grouped.reset_index().sort_values("year").reset_index(drop=True)


def top_posts(df: pd.DataFrame, by: str = "score", n: int = 15) -> pd.DataFrame:
    columns = ["title", "subreddit", "score", "num_comments", "created_utc", "permalink", "matched_phrases"]
    if df.empty:
        return pd.DataFrame(columns=columns)
    ordered = df.sort_values([by, "created_utc"], ascending=[False, False]).head(n)
    return ordered[columns].reset_index(drop=True)


def flair_counts(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    columns = ["flair", "posts"]
    if df.empty:
        return pd.DataFrame(columns=columns)
    flaired = df[df["flair"] != ""]
    if flaired.empty:
        return pd.DataFrame(columns=columns)
    counts = flaired.groupby("flair")["id"].count().sort_values(ascending=False).head(n)
    return counts.reset_index().rename(columns={"id": "posts"})


def top_terms(df: pd.DataFrame, n: int = 1, k: int = 25, exclude: Iterable[str] = ()) -> pd.DataFrame:
    """Most frequent word n-grams across titles and bodies, counted once per post.

    N-grams that contain an excluded token (normally the words of the tracked
    phrases themselves) are dropped so the table shows the context around the
    phrases rather than the phrases again.
    """
    excluded = {word.lower() for word in exclude}
    counter: Counter = Counter()
    for title, body in zip(df["title"], df["body"]):
        tokens = tokenize(f"{title}\n{body}")
        grams = set()
        for index in range(len(tokens) - n + 1):
            gram = tuple(tokens[index : index + n])
            if not excluded.intersection(gram):
                grams.add(gram)
        counter.update(grams)
    rows = [{"term": " ".join(gram), "posts": count} for gram, count in counter.most_common(k)]
    return pd.DataFrame(rows, columns=["term", "posts"])


def _md_escape(text: Any) -> str:
    return str(text).replace("\r", " ").replace("\n", " ").replace("|", "\\|")


def _md_link(text: str, url: str) -> str:
    # Pipes are escaped later by _format_cell, once, when the row is rendered.
    label = str(text).replace("\r", " ").replace("\n", " ").replace("[", "(").replace("]", ")")
    return f"[{label}]({url})" if url else label


def _format_cell(value: Any, floatfmt: str) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return floatfmt.format(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, (list, tuple)):
        return _md_escape(", ".join(str(item) for item in value))
    return _md_escape(value)


def df_to_markdown(df: pd.DataFrame, columns: Optional[Sequence[str]] = None, floatfmt: str = "{:.1f}") -> str:
    """Render a frame as a GitHub-flavoured Markdown table without extra dependencies."""
    if df.empty:
        return "_No data._"
    names = list(columns) if columns else list(df.columns)
    lines = ["| " + " | ".join(_md_escape(name) for name in names) + " |"]
    lines.append("| " + " | ".join("---" for _ in names) + " |")
    # to_dict keeps each column's own type; iterrows would upcast whole rows to float.
    for record in df.to_dict("records"):
        lines.append("| " + " | ".join(_format_cell(record[name], floatfmt) for name in names) + " |")
    return "\n".join(lines)


def _posts_table(posts: pd.DataFrame) -> str:
    if posts.empty:
        return "_No data._"
    view = posts.copy()
    view["post"] = [_md_link(title, link) for title, link in zip(view["title"], view["permalink"])]
    view["date"] = view["created_utc"].dt.strftime("%Y-%m-%d")
    view["phrases"] = view["matched_phrases"].apply(lambda items: ", ".join(items))
    view = view.rename(columns={"num_comments": "comments"})
    return df_to_markdown(view, ["post", "subreddit", "score", "comments", "date", "phrases"])


def build_report(
    df: pd.DataFrame,
    phrases: Optional[Sequence[str]] = None,
    title: str = "Reddit Mention Radar report",
    recent_months: int = 24,
) -> str:
    """Compose the full Markdown report."""
    stats = overview(df)
    lines: List[str] = [f"# {title}", ""]
    if not stats["posts"]:
        lines.append("No posts matched the tracked phrases.")
        return "\n".join(lines) + "\n"

    phrase_order = list(phrases) if phrases else stats["phrases"]
    phrase_tokens = {token for phrase in phrase_order for token in re.split(r"[\s-]+", phrase.lower()) if token}

    lines += [
        "## Overview",
        "",
        f"- Posts analysed: {stats['posts']}",
        f"- Subreddits with matches: {stats['subreddits']}",
        f"- Date range: {stats['first_post']} to {stats['last_post']}",
        f"- Phrases tracked: {', '.join(phrase_order)}",
        f"- Total score: {stats['total_score']} (median {stats['median_score']:.0f} per post)",
        f"- Total comments: {stats['total_comments']} (median {stats['median_comments']:.0f} per post)",
        f"- Posts asking a question or for advice: {stats['question_share_pct']:.1f}%",
        f"- Text posts (as opposed to link or image posts): {stats['self_post_share_pct']:.1f}%",
        "",
        "## Posts per subreddit",
        "",
        df_to_markdown(posts_per_subreddit(df)),
        "",
        "## Mentions per phrase",
        "",
        "A post that mentions several phrases is counted once under each of them.",
        "",
        df_to_markdown(phrase_counts(df)),
        "",
        "## Phrases mentioned together",
        "",
        df_to_markdown(phrase_cooccurrence(df).head(15)),
        "",
        "## Posts per year",
        "",
        df_to_markdown(yearly_trend(df)),
        "",
        f"## Posts per month (last {recent_months} months in range)",
        "",
        df_to_markdown(monthly_trend(df, phrase_order).tail(recent_months)),
        "",
        "## Post flair",
        "",
        df_to_markdown(flair_counts(df)),
        "",
        "## Most upvoted posts",
        "",
        _posts_table(top_posts(df, "score", 15)),
        "",
        "## Most discussed posts",
        "",
        _posts_table(top_posts(df, "num_comments", 10)),
        "",
        "## Frequent words around the phrases",
        "",
        "Counted once per post; the words of the tracked phrases and common English words are left out.",
        "",
        df_to_markdown(top_terms(df, 1, 30, phrase_tokens)),
        "",
        "## Frequent two-word terms",
        "",
        df_to_markdown(top_terms(df, 2, 25, phrase_tokens)),
        "",
        "## Method",
        "",
        "- Posts were collected through the Reddit API (PRAW): a quoted search per phrase and subreddit, plus full scans of the configured listings.",
        "- Every post was re-checked locally for a whole-word match in its title or body; search results that only resembled a phrase were dropped.",
        "- Scores and comment counts are as observed at collection time.",
        "- \"Question\" posts are detected from the title: a question mark, or an opening word such as what, which, any, how, recommend, looking for, advice.",
        "",
    ]
    return "\n".join(lines)


def write_report_bundle(df: pd.DataFrame, output_dir: Union[str, Path], phrases: Optional[Sequence[str]] = None) -> Path:
    """Write report.md plus the tables behind it as CSV/JSON and return the report path."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "report.md"
    report_path.write_text(build_report(df, phrases), encoding="utf-8")
    tables = out / "tables"
    tables.mkdir(exist_ok=True)
    (tables / "overview.json").write_text(json.dumps(overview(df), indent=2), encoding="utf-8")
    posts_per_subreddit(df).to_csv(tables / "subreddits.csv", index=False)
    phrase_counts(df).to_csv(tables / "phrases.csv", index=False)
    phrase_cooccurrence(df).to_csv(tables / "phrase_pairs.csv", index=False)
    monthly_trend(df, phrases).to_csv(tables / "monthly.csv", index=False)
    yearly_trend(df).to_csv(tables / "yearly.csv", index=False)
    return report_path
