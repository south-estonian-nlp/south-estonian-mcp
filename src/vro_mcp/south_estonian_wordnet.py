"""Read-only loader for the public South Estonian WordNet (LE-WordNet WN-LMF XML)."""

from __future__ import annotations

import threading
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

WordNetRelation = Literal["antonym", "hypernym", "hyponym"]
_RELATION_TYPES: dict[str, tuple[str, ...]] = {
    "antonym": ("antonym",),
    "hypernym": ("hypernym", "instance_hypernym"),
    "hyponym": ("hyponym", "instance_hyponym"),
}
_DC_SOURCE = "{http://purl.org/dc/elements/1.1/}source"


def _lemma_keys(lemma: str) -> set[str]:
    base = unicodedata.normalize("NFC", lemma.strip().casefold())
    base = base.replace("’", "'").replace("ʼ", "'").replace("`", "'")
    out = {base}
    if base.endswith("q"):
        out.add(base[:-1] + "'")
        out.add(base[:-1])
    elif base.endswith("'"):
        out.add(base[:-1] + "q")
        out.add(base[:-1])
    return {k for k in out if k}


@dataclass(frozen=True, slots=True)
class _SynsetRecord:
    base_id: str
    lang: str
    pos: str
    ili: str
    estwn_id: str
    lemmas: tuple[str, ...]
    definitions: dict[str, str]
    relations: tuple[tuple[str, str], ...]  # (rel_type, target_base_id)


class SouthEstonianWordNet:
    """Lazy, thread-safe read-only index over `lewn-public.xml` (WN-LMF 1.0)."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._loaded = False
        # (lang, base_id) -> _SynsetRecord
        self._synsets: dict[tuple[str, str], _SynsetRecord] = {}
        # (lang, norm_lemma_key) -> list[base_id]
        self._by_lemma: dict[tuple[str, str], list[str]] = defaultdict(list)
        # base_id -> {lang: tuple[lemmas]}
        self._cross_variety: dict[str, dict[str, tuple[str, ...]]] = defaultdict(dict)

    def available(self) -> bool:
        return self.path is not None and self.path.is_file()

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            if not self.available():
                raise FileNotFoundError(f"South Estonian WordNet XML not found: {self.path}")
            assert self.path is not None
            root = ET.parse(self.path).getroot()
            for lex in root.findall("Lexicon"):
                lang = lex.attrib.get("language", "").strip()
                if not lang:
                    continue
                prefix = f"{lang}-"
                lemmas_by_syn: dict[str, list[str]] = defaultdict(list)
                for entry in lex.findall("LexicalEntry"):
                    lem_el = entry.find("Lemma")
                    if lem_el is None:
                        continue
                    written = (lem_el.attrib.get("writtenForm") or "").strip()
                    if not written:
                        continue
                    for sense in entry.findall("Sense"):
                        raw_sid = sense.attrib.get("synset", "")
                        base_id = raw_sid[len(prefix):] if raw_sid.startswith(prefix) else raw_sid
                        if base_id and written not in lemmas_by_syn[base_id]:
                            lemmas_by_syn[base_id].append(written)

                for syn in lex.findall("Synset"):
                    raw_sid = syn.attrib.get("id", "")
                    base_id = raw_sid[len(prefix):] if raw_sid.startswith(prefix) else raw_sid
                    if not base_id:
                        continue
                    pos = syn.attrib.get("partOfSpeech", "")
                    ili = syn.attrib.get("ili", "")
                    estwn_id = syn.attrib.get(_DC_SOURCE, "")
                    defs: dict[str, str] = {}
                    for d in syn.findall("Definition"):
                        d_lang = d.attrib.get("language", "")
                        d_text = (d.text or "").strip()
                        if d_lang and d_text and d_lang not in defs:
                            defs[d_lang] = d_text
                    rels: list[tuple[str, str]] = []
                    for r in syn.findall("SynsetRelation"):
                        rtype = r.attrib.get("relType", "")
                        tgt = r.attrib.get("target", "")
                        tgt_base = tgt[len(prefix):] if tgt.startswith(prefix) else tgt
                        if rtype and tgt_base:
                            rels.append((rtype, tgt_base))
                    lemmas = tuple(sorted(lemmas_by_syn.get(base_id, ())))
                    rec = _SynsetRecord(
                        base_id=base_id,
                        lang=lang,
                        pos=pos,
                        ili=ili,
                        estwn_id=estwn_id,
                        lemmas=lemmas,
                        definitions=defs,
                        relations=tuple(rels),
                    )
                    self._synsets[(lang, base_id)] = rec
                    if lemmas:
                        self._cross_variety[base_id][lang] = lemmas
                    for lem in lemmas:
                        for key in _lemma_keys(lem):
                            bucket = self._by_lemma[(lang, key)]
                            if base_id not in bucket:
                                bucket.append(base_id)
            self._loaded = True

    def _format_synset(self, rec: _SynsetRecord, *, exclude_keys: set[str] | None = None) -> dict[str, Any]:
        other_varieties = {
            olang: list(olemmas)
            for olang, olemmas in sorted(self._cross_variety.get(rec.base_id, {}).items())
            if olang != rec.lang
        }
        item: dict[str, Any] = {
            "synset_id": rec.base_id,
            "pos": rec.pos,
            "lemmas": list(rec.lemmas),
            "definitions": dict(rec.definitions),
        }
        if rec.ili:
            item["ili"] = rec.ili
        if rec.estwn_id:
            item["estwn_id"] = rec.estwn_id
        if exclude_keys is not None:
            item["synonyms"] = [
                lem for lem in rec.lemmas if not (_lemma_keys(lem) & exclude_keys)
            ]
        if other_varieties:
            item["other_varieties"] = other_varieties
        return item

    def lookup(
        self,
        word: str,
        lang: str,
        pos: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        word = word.strip()
        if not word:
            return {"error": "invalid_parameter", "detail": "Provide a non-empty lemma."}
        self._ensure_loaded()
        limit = max(1, min(limit, 50))
        keys = _lemma_keys(word)
        matched_ids: list[str] = []
        seen: set[str] = set()
        for k in sorted(keys):
            for sid in self._by_lemma.get((lang, k), ()):
                if sid not in seen:
                    seen.add(sid)
                    matched_ids.append(sid)

        senses: list[dict[str, Any]] = []
        for sid in sorted(matched_ids):
            rec = self._synsets.get((lang, sid))
            if rec is None:
                continue
            if pos and rec.pos != pos:
                continue
            senses.append(self._format_synset(rec, exclude_keys=keys))

        return {
            "word": word,
            "lang": lang,
            "total": len(senses),
            "truncated": len(senses) > limit,
            "warning": "Experimental resource (LE-WordNet): may contain sense-mapping or lemma mistakes; verify important forms with lookup_words or search_corpus.",
            "senses": senses[:limit],
        }

    def relations(
        self,
        synset_id: str,
        lang: str,
        relation: WordNetRelation | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        synset_id = synset_id.strip()
        if not synset_id:
            return {"error": "invalid_parameter", "detail": "Provide a non-empty synset_id."}
        self._ensure_loaded()
        limit = max(1, min(limit, 50))
        prefix = f"{lang}-"
        base_id = synset_id[len(prefix):] if synset_id.startswith(prefix) else synset_id
        rec = self._synsets.get((lang, base_id))
        if rec is None:
            return {
                "error": "not_found",
                "detail": f"Synset {synset_id!r} not found for variety {lang!r}.",
            }

        wanted = (relation,) if relation else ("antonym", "hypernym", "hyponym")
        grouped: dict[str, list[dict[str, Any]]] = {}
        for rel_group in wanted:
            allowed = _RELATION_TYPES[rel_group]
            targets: list[dict[str, Any]] = []
            seen: set[str] = set()
            for rtype, tgt_id in rec.relations:
                if rtype in allowed and tgt_id not in seen:
                    tgt_rec = self._synsets.get((lang, tgt_id))
                    if tgt_rec is not None:
                        seen.add(tgt_id)
                        targets.append(self._format_synset(tgt_rec))
            grouped[rel_group] = targets[:limit]

        return {
            "synset": self._format_synset(rec),
            "lang": lang,
            "warning": "Experimental resource (LE-WordNet): may contain sense-mapping or relation mistakes; verify important forms with lookup_words or search_corpus.",
            "relations": grouped,
        }
