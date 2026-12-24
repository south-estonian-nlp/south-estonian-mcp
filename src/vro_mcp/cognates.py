"""Compare words across South Estonian varieties by stem."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from .db import normalize_db_text

_SKELETON = str.maketrans({"g": "k", "b": "p", "d": "t", "ä": "a", "ö": "o", "ü": "u", "õ": "o", "w": "v", "y": "o", "q": ""})
_HEIGHT = str.maketrans({"i": "e", "u": "o"})


def stem(headword: str) -> str:
    return re.sub(r"[\s.\-'()|]", "", normalize_db_text(headword))


def _skeleton(value: str) -> str:
    """Fold common sound correspondences: initial h- (hõbõh/õbe), voicing and vowel harmony."""
    folded = value.translate(_SKELETON)
    return folded[1:] if len(folded) >= 3 and folded.startswith("h") else folded


def _frame(skeleton: str) -> str:
    """Also fold vowel height and length: isä, issa and esä have one frame."""
    return re.sub(r"(.)\1+", r"\1", skeleton.translate(_HEIGHT))


def similar(a: str, b: str) -> bool:
    """Whether two stems plausibly go back to the same word."""
    if not a or not b:
        return False
    sa, sb = _skeleton(a), _skeleton(b)
    if a == b or sa == sb or _frame(sa) == _frame(sb):
        return True
    shortest = min(len(sa), len(sb))
    if shortest < 2:
        return False
    ratio = max(SequenceMatcher(None, a, b).ratio(), SequenceMatcher(None, sa, sb).ratio())
    if (len(a) >= 2 and a[:2] == b[:2]) or sa[:2] == sb[:2]:
        return ratio >= (0.50 if shortest <= 5 else 0.62)
    return shortest >= 3 and ratio >= 0.72


def split_by_stem(by_lang: dict[str, list[str]], anchor: str | None = None) -> dict[str, dict[str, list[str]]]:
    """Separate same-stem words from words that only share the meaning.

    With an `anchor` word, cognates are the words that resemble it. Without
    one, they are the words that resemble a word of another variety.
    """
    stems = [(lang, stem(word)) for lang, words in by_lang.items() for word in words]
    if anchor:
        anchors = [stem(anchor)]
    else:
        anchors = [s for lang, s in stems if any(other != lang and similar(s, t) for other, t in stems)]
    out: dict[str, dict[str, list[str]]] = {}
    for lang, words in by_lang.items():
        for word in dict.fromkeys(words):
            kind = "cognates" if any(similar(stem(word), a) for a in anchors) else "same_meaning"
            out.setdefault(kind, {}).setdefault(lang, []).append(word)
    return out


def merge_sets(sets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join sets that list exactly the same words under different meanings."""
    merged: dict[str, dict[str, Any]] = {}
    for item in sets:
        key = repr([item.get(name) for name in ("cognates", "same_meaning", "synonyms")])
        if key in merged:
            merged[key]["meanings"] = list(dict.fromkeys(merged[key]["meanings"] + item["meanings"]))
        else:
            merged[key] = item
    return list(merged.values())
