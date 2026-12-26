"""Words that are often used together, counted from the texts of the installed dataset.

Every number and example comes from `corpus_units`, the same texts `search_corpus` shows.
The word list (`word_frequencies`) is not used.
"""
from __future__ import annotations

import math
import random
import re
import threading
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from typing import Any

from .tokenization import WORD_RE

SPAN = 3  # words on each side
MIN_COUNT = 3
MIN_DOCUMENTS = 2
MAX_UNITS = 3000  # texts read for one word
BACKGROUND_UNITS = 20_000  # texts that show how common every word is
_CHUNK = 500
_CLAUSE_END = re.compile(r"[.,;:!?()\[\]«»„“”\"…\n]|\s[-–—]\s")
_MARKS = re.compile(r"['ʼ´’‘`]")

Lemmatize = Callable[[list[str]], dict[str, list[str]]]


def key(word: str) -> str:
    """One spelling for counting: apostrophes and the final glottal stop are written in many ways."""
    folded = _MARKS.sub("", word.lower())
    return folded[:-1] if len(folded) > 2 and folded.endswith("q") else folded


def _clauses(text: str) -> Iterable[list[str]]:
    for part in _CLAUSE_END.split(text):
        if words := WORD_RE.findall(part):
            yield words


class Background:
    """How often each word occurs, from an even sample of a variety's texts. Kept in memory."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: dict[tuple[Any, str], tuple[Counter[str], int]] = {}

    def get(self, conn: Any, signature: Any, lang: str) -> tuple[Counter[str], int]:
        with self._lock:
            if (signature, lang) not in self._counts:
                ids = [row[0] for row in conn.execute("SELECT id FROM corpus_units WHERE lang = ?", (lang,)).fetchall()]
                counts: Counter[str] = Counter()
                for text, _ in _read(conn, _sample(ids, BACKGROUND_UNITS), lang):
                    counts.update(key(word) for word in WORD_RE.findall(text))
                self._counts[signature, lang] = counts, max(1, counts.total())
            return self._counts[signature, lang]


def _sample(ids: list[int], size: int) -> list[int]:
    return sorted(random.Random(0).sample(ids, size)) if len(ids) > size else ids


def _read(conn: Any, ids: list[int], lang: str) -> Iterable[tuple[str, str]]:
    for i in range(0, len(ids), _CHUNK):
        chunk = ids[i : i + _CHUNK]
        yield from conn.execute(
            # "+" keeps SQLite from reading the whole language index for every chunk.
            f"SELECT text, doc_id FROM corpus_units WHERE id IN ({','.join('?' * len(chunk))}) "
            "AND +lang = ?", (*chunk, lang),
        ).fetchall()


def _units(conn: Any, forms: list[str], lang: str) -> tuple[list[tuple[str, str]], bool]:
    """Texts of the variety that contain one of the forms, and whether there were more than were read."""
    phrases = {" ".join(re.findall(r"[^\W_]+", form.lower())) for form in forms}
    query = " OR ".join(f'"{phrase}"' for phrase in sorted(phrases) if phrase)
    ids = [row[0] for row in conn.execute("SELECT rowid FROM corpus_fts WHERE corpus_fts MATCH ?", (query,)).fetchall()]
    random.Random(0).shuffle(ids)
    out: list[tuple[str, str]] = []
    for i in range(0, len(ids), _CHUNK):
        out += _read(conn, ids[i : i + _CHUNK], lang)
        if len(out) >= MAX_UNITS:
            return out[:MAX_UNITS], True
    return out, False


def combinations(
    conn: Any, background: tuple[Counter[str], int], forms: list[str], lang: str, lemmatize: Lemmatize, limit: int,
) -> dict[str, Any]:
    """Rank the neighbours of a word, given all of its `forms`, by how far they exceed chance."""
    units, sampled = _units(conn, forms, lang)
    own = {key(form) for form in forms}
    seen: set[tuple[str, ...]] = set()
    pairs: dict[str, list[tuple[str, str, str]]] = defaultdict(list)  # neighbour: (phrase, document, text)
    names: Counter[str] = Counter()
    surface: dict[str, Counter[str]] = defaultdict(Counter)
    total = places = 0
    for text, document in units:
        for words in _clauses(text):
            keys = [key(word) for word in words]
            for i, word_key in enumerate(keys):
                if word_key not in own:
                    continue
                first, last = max(0, i - SPAN), min(len(words), i + SPAN + 1)
                window = tuple(keys[first:last])
                if window in seen:  # the same line reprinted elsewhere
                    continue
                seen.add(window)
                total += 1
                near: set[str] = set()
                for j in range(first, last):
                    if keys[j] in own or len(keys[j]) < 2:
                        continue
                    places += 1
                    if keys[j] in near:
                        continue
                    near.add(keys[j])
                    names[keys[j]] += words[j][0].isupper() and j > 0
                    surface[keys[j]][words[j].lower()] += 1
                    pairs[keys[j]].append((" ".join(words[min(i, j) : max(i, j) + 1]).lower(), document, text))
    if not total:
        return {"occurrences": 0, "combinations": []}

    # Join the forms of one neighbour. A form with several base forms goes to the best supported one.
    common = {k: surface[k].most_common(1)[0][0] for k in pairs if names[k] <= len(pairs[k]) / 2}
    lemmas = lemmatize(list(common.values()))
    support: Counter[str] = Counter()
    for k, form in common.items():
        for lemma in lemmas.get(form) or [form]:
            support[lemma] += len(pairs[k])
    groups: dict[str, list[str]] = defaultdict(list)
    for k, form in common.items():
        groups[max(lemmas.get(form) or [form], key=lambda lemma: support[lemma])].append(k)

    counts, size = background
    ranked = []
    for lemma, members in groups.items():
        found = [item for k in members for item in pairs[k]]
        if len(found) < MIN_COUNT or len({document for _, document, _ in found}) < MIN_DOCUMENTS:
            continue
        expected = places * (sum(counts[k] for k in members) + 0.5) / size
        if len(found) >= 2 * expected:
            score = 2 * (len(found) * math.log(len(found) / expected) - (len(found) - expected))
            ranked.append((score, lemma, found))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    out = []
    for _, lemma, found in ranked[:limit]:
        phrases = Counter(phrase for phrase, _, _ in found)
        usual = [phrase for phrase, _ in sorted(phrases.items(), key=lambda p: (-p[1], len(p[0]), p[0]))[:3]]
        example = min((text for phrase, _, text in found if phrase == usual[0]), key=lambda t: (abs(len(t) - 60), t))
        out.append({"word": lemma, "count": len(found), "phrases": usual, "example": " ".join(example.split())[:200]})
    return {"occurrences": total, **({"sampled": True} if sampled else {}), "combinations": out}
