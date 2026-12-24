"""Find Standard Estonian words in South Estonian text.

No single signal is reliable enough on its own, so a word is reported only when
the variety gives no support for it (the GiellaLT analyser does not know it and
it is not an attested corpus form) and something points to Estonian: an
Estonian-looking ending, the Estonian side of the dataset, or the language
identification model.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any

from . import langid
from .estonian_leakage import SEVERITY_RANK, EstonianLeakageLinter
from .tokenization import tokenize

LANGID_THRESHOLD = 0.5


def check_text(
    text: str,
    lang: str,
    linter: EstonianLeakageLinter,
    recognized: Callable[[list[str]], set[str] | None],
    attested: Callable[[list[str]], set[str] | None],
    estonian: Callable[[Iterable[str]], set[str] | None],
    *,
    limit: int = 100,
    detail: bool = False,
) -> dict[str, Any]:
    """Suspected Estonian words of a text, most frequent first.

    The three lookups return the matching subset of the given words, or None
    when their resource is not installed.
    """
    model = langid.load()
    ranked = model.identify(text)
    et = model.labels.index("et")
    tagged: dict[str, float] = {}
    for word, probabilities in model.tag_words(text):
        key = word.casefold()
        tagged[key] = max(tagged.get(key, 0.0), float(probabilities[et]))

    tokens = tokenize(text)
    counts = Counter(token.casefold() for token in tokens)
    surface: dict[str, str] = {}
    for token in tokens:
        # A lowercase occurrence shows that the word is not a proper name.
        if token.casefold() not in surface or token.islower():
            surface[token.casefold()] = token
    words = list(surface.values())
    known = recognized(words)
    candidates = words if known is None else [word for word in words if word not in known]
    seen = attested(candidates)
    unattested = candidates if seen is None else [word for word in candidates if word not in seen]
    in_estonian = estonian(unattested)

    flagged: list[dict[str, Any]] = []
    for word in candidates:
        rules = [rule for rule in linter.lint_words(word).get(word, []) if SEVERITY_RANK[rule["severity"]] >= 2]
        evidence = ["ending"] if rules else []
        if in_estonian and word in in_estonian:
            evidence.append("estonian_vocabulary")
        if tagged.get(word.casefold(), 0.0) > LANGID_THRESHOLD:
            evidence.append("language_id")
        if not evidence:
            continue
        item: dict[str, Any] = {"word": word, "evidence": evidence}
        if counts[word.casefold()] > 1:
            item["count"] = counts[word.casefold()]
        if detail and rules:
            item["hints"] = [rule["hint"] for rule in rules]
        flagged.append(item)
    flagged.sort(key=lambda item: (-len(item["evidence"]), -item.get("count", 1)))

    missing = [
        name for name, result in (("analyser", known), ("word_bag", seen), ("estonian_vocabulary", in_estonian))
        if result is None
    ]
    return {
        "lang": lang,
        "language": {label: round(p, 2) for label, p in ranked[:3] if p >= 0.05},
        "words": len(tokens),
        "flagged_count": len(flagged),
        "flagged": flagged[:limit],
        **({"unavailable_signals": missing} if missing else {}),
    }
