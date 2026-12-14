"""Copy of vro-corpora/scripts/lib/umaleht_glyph_words.py (keep in sync).

Word-level repair of Uma Leht legacy-font glyphs in text without PDF spans.

The PDF decoder (scripts/lib/umaleht_fonts.py) needs the original spans. Text
that reached other sources (SMUGRI4 copies of Uma Leht, wiki/fiction quotes)
only has the glyph letters left: palïo for pall'o, þanr for žanr. This module
repairs such words from committed evidence in
configs/text_repairs/umaleht_font_2026_12_13.json:

- word_map: damaged word -> decoded word, learned from the verified PDF
  decoding (docs/audits/umaleht_font_decoding_2026_12_13/affected_units.tsv),
  plus words resolved against the decoded Uma Leht vocabulary and words checked
  by hand in context;
- genuine: words that look damaged but are real (Rēzekne);
- zh_sh rule: a word whose only glyphs are þ/ð is ž/š (garaaþõ, dþinn), but only
  in a text that already has a word_map hit and is not Icelandic.

Only words of 2+ letters with a Windows-1252 slot letter are touched, so Seto
ś/ļ spelling and Baltic letters stay as written; in text known to be Uma Leht
(assume_damaged) the word map also covers its Baltic-letter glyphs (Aśa).
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

POLICY = "umaleht-glyph-words-v1"
CONFIG = Path(__file__).resolve().parent / "rules/umaleht-glyph-words.json"

WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]*)*")
CP1252_GLYPHS = frozenset("ÂÇÈËÌÏÐÑÒÙÚÞâçèëìïðñòùúþ")
ZH_SH = str.maketrans("þÞðÐ", "žŽšŠ")
ICELANDIC = re.compile(r"[^\W\d_]*(?:[þðÞÐ][^\W\d_]*[áíóæ]|[áíóæ][^\W\d_]*[þðÞÐ])")
# Letters that mark a word as foreign rather than damaged (no glyph slot uses them).
_FOREIGN = re.compile(r"[áíóæøåãéêîôûýÿœß]")


@lru_cache(maxsize=None)
def load(path: str | None = None) -> dict:
    data = json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    data["genuine"] = frozenset(data["genuine"])
    return data


def _candidate(word: str) -> bool:
    glyphs = [c for c in word if c in CP1252_GLYPHS]
    return len(word) >= 2 and bool(glyphs)


def repair_word(word: str, *, word_map: dict[str, str], genuine=frozenset(), zh_sh: bool = False,
                extra_map: dict[str, str] | None = None, known_umaleht: bool = False) -> str | None:
    if extra_map and word in extra_map:  # verified for this very document
        return extra_map[word]
    if word in genuine:
        return None
    # In known Uma Leht text the Baltic letters of the 2020-2023 issues (Aśa, Olļ) are glyphs too.
    if known_umaleht and len(word) >= 2 and word in word_map:
        return word_map[word]
    if not _candidate(word):
        return None
    if word in word_map:
        return word_map[word]
    if zh_sh and set(c for c in word if c in CP1252_GLYPHS) <= set("þÞðÐ") and not _FOREIGN.search(word):
        return word.translate(ZH_SH)
    return None


def plan(text: str, *, extra_map: dict[str, str] | None = None, config: str | None = None,
         assume_damaged: bool = False) -> tuple[dict[str, str], bool]:
    """Return (word_map, zh_sh allowed) for one text (a whole source document).
    assume_damaged: the text is a known copy of Uma Leht (SMUGRI4 umaleht), so
    þ/ð words need no other damaged word as evidence."""
    data = load(config)
    word_map = data["word_map"]
    words = WORD.findall(text)
    evidence = assume_damaged or any(w in (extra_map or {}) or (_candidate(w) and w in word_map and w not in data["genuine"]) for w in words)
    return word_map, evidence and not ICELANDIC.search(text)


def repair_text(text: str, *, extra_map: dict[str, str] | None = None, config: str | None = None,
                assume_damaged: bool = False) -> str:
    word_map, zh_sh = plan(text, extra_map=extra_map, config=config, assume_damaged=assume_damaged)
    genuine = load(config)["genuine"]

    def sub(m: re.Match) -> str:
        new = repair_word(m.group(0), word_map=word_map, genuine=genuine, zh_sh=zh_sh, extra_map=extra_map,
                          known_umaleht=assume_damaged)
        return m.group(0) if new is None else new
    return WORD.sub(sub, text)


def zh_sh_slot_fixer(text: str):
    """For known Uma Leht text: a re.sub replacement that repairs only the Š/Ž slot
    words (Ðetlandi -> Šetlandi, Þačeki -> Žačeki), as vro v1.9.12 (umaleht_font_v2).
    Icelandic text keeps its þ/ð; real headline-font ś (naaś) is not touched."""
    _, zh_sh = plan(text, assume_damaged=True)
    genuine = load()["genuine"]

    def sub(m: re.Match) -> str:
        word = m.group(0)
        if not set(word) & set("þÞðÐ"):
            return word
        new = repair_word(word, word_map={}, genuine=genuine, zh_sh=zh_sh)
        return word if new is None else new
    return sub


def repair_zh_sh_slots(text: str) -> str:
    return WORD.sub(zh_sh_slot_fixer(text), text)
