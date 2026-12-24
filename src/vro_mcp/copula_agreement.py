from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from typing import TypedDict


# Restrict the check to adjacent words at the start of a simple clause.
_OPENING_PAIR = re.compile(r"(?:\A|(?<=[.!?])\s+)\s*([^\s.,!?;:]+)[ \t]+([^\s.,!?;:]+)")
_PROFILES = {
    "vro": ("olõma", {"Sg1": "olõ", "Sg2": "olõt"}),
    "mulgi": ("olema", {"Sg1": "ole", "Sg2": "olet"}),
    "seto": ("olõma", {"Sg1": "olõ", "Sg2": "olõt"}),
}
# Clause-initial words that can only be pronouns before a form of "to be", even when
# the analysers list other readings. Mulgi "sa" and "sia" can also be nouns (sia "pig").
_PRONOUNS = {
    "vro": {"ma": "Sg1", "maq": "Sg1", "mina": "Sg1", "sa": "Sg2", "saq": "Sg2", "sina": "Sg2"},
    "seto": {"ma": "Sg1", "mina": "Sg1", "sa": "Sg2", "sina": "Sg2"},
    "mulgi": {"ma": "Sg1", "mia": "Sg1", "mina": "Sg1", "sina": "Sg2"},
}
# Spelling and dialect marks that do not change the person of a verb reading.
_MARKS = re.compile(r"\+(?:Err|Use)/[^+]+")
_OTHER_PERSONS = {
    "Sg1": frozenset({"Sg2", "Sg3", "Pl3"}),
    "Sg2": frozenset({"Sg3", "Pl3"}),
}


class GrammarFinding(TypedDict):
    word: str
    span: list[int]
    code: str
    suggestions: list[str]


def opening_pairs(text: str) -> list[tuple[str, str, re.Match[str]]]:
    return [
        (unicodedata.normalize("NFC", match[1].lower()),
         unicodedata.normalize("NFC", match[2].lower()), match)
        for match in _OPENING_PAIR.finditer(text)
    ]


def copula_findings(
    lang: str,
    pairs: list[tuple[str, str, re.Match[str]]],
    analyses: dict[str, set[str]],
) -> Iterator[GrammarFinding]:
    lemma, forms = _PROFILES[lang]
    prefix = f"{lemma}+V+Act+Ind+Prs+"
    previous_start = 0
    start = 0
    for subject, verb, match in pairs:
        person = _PRONOUNS[lang].get(subject)
        if person is None:
            continue
        verb_readings = {_MARKS.sub("", reading) for reading in analyses.get(verb, set())}
        if not verb_readings or not all(
            reading.startswith(prefix) and reading.removeprefix(prefix) in _OTHER_PERSONS[person]
            for reading in verb_readings
        ):
            continue
        replacement = forms[person]
        if match[2].isupper():
            replacement = replacement.upper()
        elif match[2].istitle():
            replacement = replacement.title()
        # Divvun uses UTF-16 code units for the public grammar span.
        start += len(match.string[previous_start:match.start(2)].encode(
            "utf-16-le", errors="surrogatepass",
        )) // 2
        previous_start = match.start(2)
        end = start + len(match[2].encode("utf-16-le", errors="surrogatepass")) // 2
        yield {
            "word": match[2],
            "span": [start, end],
            "code": "copula-agreement",
            "suggestions": [replacement],
        }
