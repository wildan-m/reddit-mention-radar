"""CSV and JSON Lines writers for collected posts."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable, List, Union

from .collector import CSV_COLUMNS, Post


def write_csv(posts: Iterable[Post], path: Union[str, Path]) -> Path:
    """Write posts to a UTF-8 CSV with one row per post."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for post in posts:
            writer.writerow(post.to_row())
    return file_path


def write_jsonl(posts: Iterable[Post], path: Union[str, Path]) -> Path:
    """Write posts as JSON Lines, keeping matched_phrases as a list."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", encoding="utf-8") as handle:
        for post in posts:
            handle.write(json.dumps(post.to_dict(), ensure_ascii=False) + "\n")
    return file_path


def read_jsonl(path: Union[str, Path]) -> List[Post]:
    """Load posts written by write_jsonl."""
    posts: List[Post] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                posts.append(Post.from_dict(json.loads(line)))
    return posts
