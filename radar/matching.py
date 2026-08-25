"""Whole-word phrase matching against post text."""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Pattern

# Words inside a phrase may be joined by a space, a hyphen, or nothing at all.
_JOINER = r"[\s-]?"


def compile_phrase(phrase: str) -> Pattern[str]:
    """Build the regex for one phrase.

    "frame bag" matches "frame bag", "Frame-Bag", "framebag" and "frame bags",
    but not "frame baggage" or "reframe bag": every word boundary must hold and
    only a plural "s" or "es" may follow the last word.
    """
    tokens = [re.escape(token) for token in re.split(r"[\s-]+", phrase.strip().lower()) if token]
    if not tokens:
        raise ValueError("phrase must contain at least one word")
    body = _JOINER.join(tokens)
    return re.compile(rf"\b{body}(?:es|s)?\b", re.IGNORECASE)


class PhraseMatcher:
    """Finds which of the configured phrases occur in a piece of text."""

    def __init__(self, phrases: Iterable[str]) -> None:
        self._patterns: Dict[str, Pattern[str]] = {}
        for phrase in phrases:
            cleaned = phrase.strip()
            if cleaned and cleaned not in self._patterns:
                self._patterns[cleaned] = compile_phrase(cleaned)
        if not self._patterns:
            raise ValueError("at least one phrase is required")

    @property
    def phrases(self) -> List[str]:
        """Configured phrases, in configuration order."""
        return list(self._patterns)

    def find(self, *texts: str) -> List[str]:
        """Return the phrases present in any of the given texts, in configuration order."""
        joined = "\n".join(text for text in texts if text)
        if not joined:
            return []
        return [phrase for phrase, pattern in self._patterns.items() if pattern.search(joined)]

    def tokens(self) -> List[str]:
        """Every lowercase word that makes up a configured phrase."""
        words: List[str] = []
        for phrase in self._patterns:
            for token in re.split(r"[\s-]+", phrase.lower()):
                if token and token not in words:
                    words.append(token)
        return words
