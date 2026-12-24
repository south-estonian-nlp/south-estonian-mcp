"""Bundled South Estonian language identification (Apache-2.0, 3.6 MB).

NumPy port of `langid.js` from
https://huggingface.co/south-estonian-nlp/south-estonian-langid. `identify`
ranks the languages of a text; `tag_words` gives every word's language
probabilities in context.
"""
from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np

_DIR = Path(__file__).resolve().parent
_JOINERS = "'’ʼ´`‿"
_FINAL = "'’ʼ´"
MAX_WORDS = 400


def _words(text: str) -> list[tuple[int, int]]:
    """Spans of letters, combining marks and word-internal apostrophes."""
    spans: list[tuple[int, int]] = []
    i, n = 0, len(text)
    while i < n:
        if not text[i].isalpha():
            i += 1
            continue
        j = i + 1
        while j < n and (
            text[j].isalpha()
            or ((0x300 <= ord(text[j]) <= 0x36F or text[j] in _JOINERS) and j + 1 < n and text[j + 1].isalpha())
        ):
            j += 1
        if j < n and text[j] in _FINAL:
            j += 1
        spans.append((i, j))
        i = j
    return spans


def _softmax(x: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    e = np.exp((x - x.max(axis=-1, keepdims=True)) / temperature)
    return e / e.sum(axis=-1, keepdims=True)


class LangId:
    def __init__(self, directory: Path = _DIR) -> None:
        config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
        self.labels: list[str] = config["labels"]
        self.buckets, dim, hidden = config["buckets"], config["dim"], config["hidden"]
        self.scale, self.temperature = config["scale"], config["temperature"]
        raw = (directory / "model.bin").read_bytes()
        n = len(self.labels)
        self.embeddings = np.frombuffer(raw, np.int8, self.buckets * dim).reshape(self.buckets, dim)
        at = self.buckets * dim

        def take(*shape: int) -> np.ndarray:
            nonlocal at
            count = int(np.prod(shape))
            values = np.frombuffer(raw, "<f4", count, at).reshape(shape)
            at += 4 * count
            return values

        self.in_w, self.in_b = take(hidden, dim), take(hidden)
        self.convs = [(d, take(hidden, hidden, 5), take(hidden)) for d in (1, 2)]
        self.tag_w, self.tag_b = take(n, hidden), take(n)
        self.sent_w, self.sent_b = take(n, hidden), take(n)
        self._embed = lru_cache(maxsize=5000)(self._embed_word)

    def _embed_word(self, word: str) -> np.ndarray:
        codes = [ord(c) for c in f" {unicodedata.normalize('NFC', word).lower()} "]
        ids: list[int] = []
        for i in range(len(codes) - 1):
            v = codes[i]
            for code in codes[i + 1 : i + 5]:
                v = (31 * v + code) % self.buckets
                ids.append(v)
        v = 7
        for code in codes:
            v = (131 * v + code) % self.buckets
        ids = [*ids, v][:160]
        x = self.embeddings[ids].sum(axis=0, dtype=np.float32) * (self.scale / len(ids))
        return np.maximum(0, self.in_w @ x + self.in_b)

    def _hidden(self, words: list[str]) -> np.ndarray:
        x = np.stack([self._embed(w) for w in words])
        for dilation, w, b in self.convs:
            padded = np.pad(x, ((2 * dilation, 2 * dilation), (0, 0)))
            y = np.tile(b, (len(x), 1))
            for k in range(5):
                y = y + padded[k * dilation : k * dilation + len(x)] @ w[:, :, k].T
            x = x + np.maximum(0, y)
        return x

    def identify(self, text: str) -> list[tuple[str, float]]:
        """(language, probability) pairs, most likely first; empty without words."""
        words = [text[a:b] for a, b in _words(text)[:MAX_WORDS]]
        if not words:
            return []
        probs = _softmax(self.sent_w @ self._hidden(words).mean(axis=0) + self.sent_b, self.temperature)
        return sorted(zip(self.labels, map(float, probs)), key=lambda item: -item[1])

    def tag_words(self, text: str) -> list[tuple[str, np.ndarray]]:
        """(word, language probabilities in `labels` order) for every word of the text."""
        words = [text[a:b] for a, b in _words(text)]
        out: list[tuple[str, np.ndarray]] = []
        for start in range(0, len(words), MAX_WORDS):
            part = words[start : start + MAX_WORDS]
            out.extend(zip(part, _softmax(self._hidden(part) @ self.tag_w.T + self.tag_b)))
        return out


@lru_cache(maxsize=1)
def load() -> LangId:
    return LangId()
