import pytest

from radar.matching import PhraseMatcher, compile_phrase


@pytest.mark.parametrize(
    "text",
    [
        "Best frame bag for a gravel bike?",
        "picked up a FRAME-BAG yesterday",
        "my framebag leaks",
        "these frame bags are waterproof",
    ],
)
def test_phrase_variants_match(text):
    assert compile_phrase("frame bag").search(text)


@pytest.mark.parametrize(
    "text",
    [
        "frame baggage allowance",
        "reframe bag design",
        "frame bagel",
        "a frame, then a bag",
    ],
)
def test_phrase_boundaries_hold(text):
    assert compile_phrase("frame bag").search(text) is None


def test_plural_and_es_suffix():
    pattern = compile_phrase("pannier")
    assert pattern.search("two panniers")
    assert pattern.search("one pannier")
    assert compile_phrase("box").search("boxes")


def test_find_returns_phrases_in_configuration_order():
    matcher = PhraseMatcher(["handlebar bag", "pannier", "frame bag"])
    found = matcher.find("Frame bag or panniers for commuting?", "Also eyeing a handlebar bag.")
    assert found == ["handlebar bag", "pannier", "frame bag"]


def test_find_uses_body_as_well_as_title():
    matcher = PhraseMatcher(["saddle bag"])
    assert matcher.find("New bike day", "Came with a saddle bag.") == ["saddle bag"]
    assert matcher.find("New bike day", "") == []
    assert matcher.find("", "") == []


def test_duplicate_and_blank_phrases_are_dropped():
    matcher = PhraseMatcher(["pannier", " pannier ", "", "rack bag"])
    assert matcher.phrases == ["pannier", "rack bag"]
    assert matcher.tokens() == ["pannier", "rack", "bag"]


def test_empty_phrase_list_rejected():
    with pytest.raises(ValueError):
        PhraseMatcher(["", "  "])
    with pytest.raises(ValueError):
        compile_phrase("   ")
