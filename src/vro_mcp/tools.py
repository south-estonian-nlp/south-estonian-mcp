from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import Any

from . import combinations, langid, purity
from .cognates import merge_sets, split_by_stem
from .config import Settings
from .correction import CorrectionSuggester
from .db import HAS_VECTOR_SEARCH, SouthEstonianStore, _norm_gloss, libsql, normalize_db_text
from . import estonian_morph
from .estonian_leakage import (
    SOUTH_ESTONIAN_LANGS,
    EstonianLeakageLinter,
    normalize_language_code,
)
from .grammar_rules import PROVEN, REASONS
from .giella import GIELLA_CAPABILITIES, GiellaAdapter, normalize_giella_lang
from .neurotolge import NeurotolgeClient
from .south_estonian_wordnet import SouthEstonianWordNet
from .tokenization import tokenize

# Per-tool input caps. The dictionary/corpus tools return heavy payloads, so
# they are capped low; the word-bag and analyzer tools return tiny per-item
# results and can take many more inputs in one call.
LOOKUP_CAP = 15
CONVERT_CAP = 50
USAGE_CAP = 15
EXISTS_CAP = 100
ANALYZE_CAP = 100
LEAKAGE_CAP = 100
UNRECOGNIZED_LIMIT = 500
_COUNT_WORD_RE = re.compile(
    r"[^\W_]+(?:(?:['ʼ´’‘-][^\W_]+)|(?:[.,][0-9]+))*",
    re.UNICODE,
)
_SENTENCE_END_RE = re.compile(r"[.!?…]+(?:[\"')\]\}»”’]+)?(?=\s|$)")
SUGGESTION_LIMIT = 3
COMBINATIONS_LIMIT = 30
COMBINATIONS_KEPT = 256  # words whose combinations stay in memory
FINDING_LIMIT_DEFAULT = 10
FINDING_LIMIT_MAX = 50
CORPUS_POLICY_ID = "south-estonian-public-v2"
CORE_RESOURCE_TOPICS: dict[str, str] = {
    "overview": "01-overview-and-orthography.md",
    "nouns": "02-noun-morphology-and-cases.md",
    "verbs": "03-verb-conjugation-and-negation.md",
    "vocabulary": "04-distinctive-vocabulary-and-false-friends.md",
    "sources": "05-corpus-and-dialect-sources.md",
    "guide": "06-translator-and-editor-guide.md",
}
CANONICAL_RESOURCE_TOPICS: dict[str, str] = {
    **CORE_RESOURCE_TOPICS,
    "pronouns": "07-pronouns.md",
    "comparison": "08-comparison.md",
    "numerals": "09-numerals.md",
    "inflection-tables": "10-inflection-tables.md",
    "paradigms": "11-paradigms.md",
}
_RESOURCE_TOPIC_BY_FILE = {fname: topic for topic, fname in CANONICAL_RESOURCE_TOPICS.items()}
RESOURCE_TOPICS: dict[str, str] = {
    **CANONICAL_RESOURCE_TOPICS,
    "orthography": "01-overview-and-orthography.md",
    "overview-and-orthography": "01-overview-and-orthography.md",
    "01": "01-overview-and-orthography.md",
    "01-overview-and-orthography": "01-overview-and-orthography.md",
    "noun-cases": "02-noun-morphology-and-cases.md",
    "noun-morphology": "02-noun-morphology-and-cases.md",
    "noun-morphology-and-cases": "02-noun-morphology-and-cases.md",
    "02": "02-noun-morphology-and-cases.md",
    "02-noun-morphology-and-cases": "02-noun-morphology-and-cases.md",
    "verb-conjugation": "03-verb-conjugation-and-negation.md",
    "verb-conjugation-and-negation": "03-verb-conjugation-and-negation.md",
    "03": "03-verb-conjugation-and-negation.md",
    "03-verb-conjugation-and-negation": "03-verb-conjugation-and-negation.md",
    "lexicon": "04-distinctive-vocabulary-and-false-friends.md",
    "false-friends": "04-distinctive-vocabulary-and-false-friends.md",
    "distinctive-vocabulary": "04-distinctive-vocabulary-and-false-friends.md",
    "distinctive-vocabulary-and-false-friends": "04-distinctive-vocabulary-and-false-friends.md",
    "04": "04-distinctive-vocabulary-and-false-friends.md",
    "04-distinctive-vocabulary-and-false-friends": "04-distinctive-vocabulary-and-false-friends.md",
    "corpus": "05-corpus-and-dialect-sources.md",
    "dialect-sources": "05-corpus-and-dialect-sources.md",
    "corpus-and-dialect-sources": "05-corpus-and-dialect-sources.md",
    "05": "05-corpus-and-dialect-sources.md",
    "05-corpus-and-dialect-sources": "05-corpus-and-dialect-sources.md",
    "translator": "06-translator-and-editor-guide.md",
    "translator-prompt": "06-translator-and-editor-guide.md",
    "translator-guide": "06-translator-and-editor-guide.md",
    "translator-and-editor-guide": "06-translator-and-editor-guide.md",
    "06": "06-translator-and-editor-guide.md",
    "06-translator-and-editor-guide": "06-translator-and-editor-guide.md",
    "asõsõnaq": "07-pronouns.md",
    "07": "07-pronouns.md",
    "07-pronouns": "07-pronouns.md",
    "adjectives": "08-comparison.md",
    "adjective-comparison": "08-comparison.md",
    "08": "08-comparison.md",
    "08-comparison": "08-comparison.md",
    "numbers": "09-numerals.md",
    "arvsõnaq": "09-numerals.md",
    "09": "09-numerals.md",
    "09-numerals": "09-numerals.md",
    "inflection_tables": "10-inflection-tables.md",
    "tables": "10-inflection-tables.md",
    "declension": "10-inflection-tables.md",
    "conjugation": "10-inflection-tables.md",
    "käänamistabel": "10-inflection-tables.md",
    "10": "10-inflection-tables.md",
    "10-inflection-tables": "10-inflection-tables.md",
    "inflection-types": "11-paradigms.md",
    "inflection_types": "11-paradigms.md",
    "tyybiq": "11-paradigms.md",
    "11": "11-paradigms.md",
    "11-paradigms": "11-paradigms.md",
}


def _south_estonian_lemmas(et_lemma: str, entries: list[dict[str, Any]]) -> list[str]:
    """Headwords whose `et` gloss is exactly the Estonian lemma (or identical headwords)."""
    key = _norm_gloss(et_lemma)
    out: list[str] = []
    for entry in entries:
        exact = entry.get("matched_via") == "headword" or any(
            key in {_norm_gloss(part) for part in re.split(r"[;,]", str(d.get("text") or ""))}
            for d in entry.get("definitions") or []
            if d.get("target_lang") == "et"
        )
        if not exact:
            continue
        # Dictionary notation: '.' marks compound boundaries (jumala.orjus).
        headword = str(entry.get("headword") or "").replace(".", "").strip(" ,;")
        if headword and " " not in headword and headword not in out:
            out.append(headword)
    return out


def _prepare_batch(value: str | list[str] | None, cap: int) -> tuple[list[str], int]:
    """Normalise a single string or a list into a stripped, de-duplicated,
    order-preserving list capped at ``cap``. Returns (kept, dropped_count)."""
    if value is None:
        items: list[str] = []
    elif isinstance(value, str):
        items = [value]
    else:
        items = list(value)

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in items:
        text = item.strip() if isinstance(item, str) else str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        cleaned.append(text)

    dropped = max(0, len(cleaned) - cap)
    return cleaned[:cap], dropped


def _per_item_limit(limit: int | None, batched: bool) -> int:
    """Per-query result limit: smaller defaults/ceilings when batching to keep
    the combined payload manageable."""
    ceiling = 10 if batched else 50
    if limit is None:
        return 3 if batched else 10
    return max(1, min(int(limit), ceiling))


def _output_limit(limit: int | None, default: int = 50, maximum: int = UNRECOGNIZED_LIMIT) -> int:
    if limit is None:
        return default
    return max(1, min(int(limit), maximum))


def _finding_limit(limit: int | None) -> int:
    if limit is None:
        return FINDING_LIMIT_DEFAULT
    return max(1, min(int(limit), FINDING_LIMIT_MAX))


_FINAL_GLOTTAL = re.compile(r"[q’'ʼ´`ʔ]\Z", re.IGNORECASE)


def _spelling_variants(word: str) -> list[str]:
    """The word first, then its other likely spellings: older y for õ, and the final glottal stop."""
    out = [word]
    modern = word.replace("y", "õ").replace("Y", "Õ")
    for form in (word, modern):
        stem = _FINAL_GLOTTAL.sub("", form)
        out += [form, *((f"{stem}{mark}" for mark in ("q", "’", "")) if stem != form else (f"{form}q", f"{form}’"))]
    return [form for form in dict.fromkeys(out) if form]


def _lemmas(lines: list[str]) -> list[str]:
    """Dictionary forms from analyser output. A compound reading counts only when there is no other."""
    readings = [line.split("\t")[1] for line in lines if not line.rstrip().endswith("+?")]
    readings = [reading for reading in readings if not reading.endswith("+X")]  # known form, unknown dictionary form
    whole = [reading for reading in readings if "#" not in reading]
    return list(dict.fromkeys(
        "".join(part.split("+", 1)[0] for part in reading.split("#")) for reading in whole or readings
    ))[:5]


def _parse_grammar_lines(lines: list[str], text: str | None = None) -> list[dict[str, Any]]:
    """Findings from divvun-checker's JSON output. Spans are UTF-16 code units."""
    errors: list[dict[str, Any]] = []
    cursor = 0
    for line in lines:
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        base = 0
        fragment = payload.get("text")
        if text is not None and isinstance(fragment, str):
            start = text.find(fragment, cursor)
            if start < 0 and fragment.endswith("\n"):
                fragment = fragment.rstrip("\n")
                start = text.find(fragment, cursor)
            if start < 0:
                continue
            cursor = start + len(fragment)
            base = len(text[:start].encode("utf-16-le", "surrogatepass")) // 2
        for item in payload.get("errs", []):
            if (
                isinstance(item, list)
                and len(item) >= 7
                and type(item[1]) is int
                and type(item[2]) is int
            ):
                suggestions = item[5] if isinstance(item[5], list) else []
                code = item[3] if isinstance(item[3], str) and item[3] else item[4]
                message = item[4] if isinstance(item[4], str) else ""
                entry: dict[str, Any] = {
                    "word": item[0], "span": [base + item[1], base + item[2]], "code": code,
                    "suggestions": suggestions[:SUGGESTION_LIMIT],
                }
                if message and message != code:
                    entry["message"] = message
                errors.append(entry)
    return errors


def _count_text(text: str) -> dict[str, int]:
    words = len(_COUNT_WORD_RE.findall(text))
    sentence_marks = len(_SENTENCE_END_RE.findall(text))
    estimated_sentences = max(1, sentence_marks) if words else 0
    return {
        "characters": len(text),
        "words": words,
        "estimated_sentences": estimated_sentences,
    }


class VroTools:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._init_lock = threading.Lock()
        self.giella = GiellaAdapter(
            settings.analyzer_cmd,
            settings.generator_cmd,
            settings.speller_cmd,
            settings.grammar_cmd,
            giella_share_dir=settings.giella_share_dir,
        )
        self.neurotolge = NeurotolgeClient(settings.neurotolge_base_url)
        self.wordnet = SouthEstonianWordNet(settings.wordnet_xml)
        self.estonian_leakage = EstonianLeakageLinter()
        self._word_background = combinations.Background()
        self._word_combinations: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
        self._lint_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="lint")
        self._south_estonian_store: SouthEstonianStore | None = None
        self.correction_suggester = CorrectionSuggester(self._get_south_estonian(), self.giella)
        self._nano_runner: Any | None = None
        self._classifier_runner: Any | None = None
        self._mt_runner: Any | None = None
        self._linters: dict[str, EstonianLeakageLinter] = {}

    def _get_lock(self) -> threading.Lock:
        lock = getattr(self, "_init_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._init_lock = lock
        return lock

    def _get_south_estonian(self) -> SouthEstonianStore:
        store = getattr(self, "_south_estonian_store", None)
        if store is None:
            with self._get_lock():
                store = getattr(self, "_south_estonian_store", None)
                if store is None:
                    store = SouthEstonianStore(self.settings.south_estonian_db)
                    self._south_estonian_store = store
        return store

    def _get_nano(self) -> Any:
        if not HAS_VECTOR_SEARCH:
            raise ImportError("Vector search needs the libsql package: pip install 'south-estonian-mcp[semantic]'")
        runner = getattr(self, "_nano_runner", None)
        if runner is None:
            with self._get_lock():
                runner = getattr(self, "_nano_runner", None)
                if runner is None:
                    from .runners.embeddings import VoyageNanoRunner

                    runner = VoyageNanoRunner(self.settings.models_dir / "voyage_4_nano")
                    self._nano_runner = runner
        return runner

    def _get_classifier(self) -> Any:
        runner = getattr(self, "_classifier_runner", None)
        if runner is None:
            with self._get_lock():
                runner = getattr(self, "_classifier_runner", None)
                if runner is None:
                    from .runners.classifier import LanguageClassifierRunner

                    runner = LanguageClassifierRunner(self.settings.models_dir / "language_id")
                    self._classifier_runner = runner
        return runner

    def _get_mt(self) -> Any:
        runner = getattr(self, "_mt_runner", None)
        if runner is None:
            with self._get_lock():
                runner = getattr(self, "_mt_runner", None)
                if runner is None:
                    from .runners.local_mt import SmugriMTRunner

                    runner = SmugriMTRunner(self.settings.models_dir / "mt_smugri_fp16")
                    self._mt_runner = runner
        return runner

    def _get_linter(self, lang: str | None = None) -> tuple[str, EstonianLeakageLinter]:
        if lang is None or not str(lang).strip():
            return "vro", self.estonian_leakage
        canon = normalize_language_code(lang)
        with self._get_lock():
            cache = getattr(self, "_linters", None)
            if cache is None:
                cache = {}
                self._linters = cache
            linter = cache.get(canon)
            if linter is None:
                linter = EstonianLeakageLinter(lang=canon, rules_dir=self.settings.rules_dir)
                cache[canon] = linter
            return canon, linter

    def _load_paradigms(self, lang: str) -> dict[str, Any]:
        with self._get_lock():
            cache = getattr(self, "_paradigms_cache", None)
            if cache is None:
                cache = {}
                self._paradigms_cache = cache
            if lang in cache:
                return cache[lang]
            path = self.settings.resources_dir / lang / "paradigms.json"
            if not path.exists():
                cache[lang] = {}
                return {}
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                types = data.get("types", {}) if isinstance(data, dict) else {}
            except Exception:
                types = {}
            cache[lang] = types
            return types

    def _attach_paradigms(self, results_by_word: dict[str, Any]) -> None:
        for entries in results_by_word.values():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                elang = entry.get("lang")
                infl_type = entry.get("inflection_type")
                if not elang or not infl_type:
                    continue
                types_map = self._load_paradigms(str(elang))
                if not types_map:
                    continue
                tokens = [t.strip() for t in re.split(r"[,;/\s]+", str(infl_type)) if t.strip()]
                matched = [types_map[t] for t in tokens if t in types_map]
                if len(matched) == 1:
                    entry["paradigm"] = matched[0]
                elif len(matched) > 1:
                    entry["paradigm"] = matched

    def lookup_words(
        self,
        words: str | list[str],
        lang: str | None = None,
        target_lang: str | None = None,
        include_inflections: bool = True,
        include_examples: bool = True,
        change_to_raw: bool = False,
        include_paradigm: bool = False,
        include_urls: bool = False,
        limit: int | None = None,
        source_slug: str | None = None,
    ) -> dict[str, Any]:
        word_list, dropped = _prepare_batch(words, LOOKUP_CAP)
        per = _per_item_limit(limit, batched=len(word_list) > 1)
        try:
            results = self._get_south_estonian().lookup_words(
                word_list,
                lang=lang,
                target_lang=target_lang,
                include_inflections=include_inflections,
                include_examples=include_examples,
                change_to_raw=change_to_raw,
                include_urls=include_urls,
                limit=per,
                source_slug=source_slug,
            )
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except (FileNotFoundError, Exception) as exc:
            if isinstance(exc, FileNotFoundError) or not self.settings.south_estonian_db.exists():
                return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)
            raise
        out: dict[str, Any] = results
        base_forms: dict[str, list[str]] = {}
        for word, entries in out.items():
            if all(entry.get("matched_via") == "fts" for entry in entries):
                base, lemmas = self._lookup_base_forms(
                    word, lang, target_lang=target_lang, include_inflections=include_inflections,
                    include_examples=include_examples, change_to_raw=change_to_raw,
                    include_urls=include_urls, limit=per, source_slug=source_slug,
                )
                out[word] = [*base, *entries][:per]
                if lemmas and not base:
                    base_forms[word] = lemmas
        if include_paradigm:
            self._attach_paradigms(out)
        if base_forms:
            out["_base_forms"] = base_forms
        if dropped:
            out["_dropped"] = dropped
        return out

    def _lookup_base_forms(self, word: str, lang: str | None, **options: Any) -> tuple[list[dict[str, Any]], list[str]]:
        """Entries for other spellings of a word and for the words it can be a form of, and those words."""
        spellings = _spelling_variants(word)
        entries: list[dict[str, Any]] = []
        base_forms: list[str] = []
        seen: set[str] = set()

        def add(forms: list[str], code: str | None, via: str) -> None:
            if not forms:
                return
            found = self._get_south_estonian().lookup_words(forms, lang=code, **options)
            for form in forms:
                hits = found.get(form, [])
                # A gloss or full-text hit would be a different word that only looks the same.
                for entry in ([e for e in hits if e.get("matched_via") == "headword"]
                              or [e for e in hits if e.get("matched_via") == "inflection"]):
                    entry.update(matched_via="spelling" if form in spellings else via, matched_form=form)
                    key = json.dumps({k: v for k, v in entry.items() if not k.startswith("matched_")}, default=str)
                    if key not in seen:
                        seen.add(key)
                        entries.append(entry)

        if " " in word:
            add(spellings[1:], lang, "spelling")
            return entries, []
        code = normalize_language_code(lang) if lang else None
        for giella_lang in (code,) if code else GIELLA_CAPABILITIES:
            if giella_lang not in GIELLA_CAPABILITIES:
                continue
            analyses = self.giella.analyze_words(spellings, lang=giella_lang).get("results", {})
            for spelling in spellings:
                lemmas = _lemmas(analyses.get(spelling, {}).get("lines", []))
                if lemmas:
                    add(lemmas, giella_lang, "lemma")
                    base_forms += lemmas
                    break
        if not entries:  # after the lemmas: without its glottal stop a form can belong to another word
            add(spellings[1:], lang, "spelling")
        return entries, list(dict.fromkeys(base_forms))

    def search_dictionary_semantic(
        self,
        query: str,
        lang: str | None = None,
        target_lang: str | None = None,
        limit: int = 10,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        cleaned = (query or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide a non-empty `query`."}
        try:
            norm_lang = normalize_language_code(lang, default=None) if (lang and lang.strip()) else None
            try:
                q_vec = self._get_nano().encode_query(cleaned)
            except (FileNotFoundError, ImportError):
                q_vec = None
            hits = self._get_south_estonian().search_dictionary_semantic(
                q_vec,
                query_text=cleaned,
                lang=norm_lang,
                target_lang=target_lang,
                limit=limit,
                include_urls=include_urls,
            )
            return {"query": cleaned, "lang": norm_lang, "mode": "hybrid" if q_vec is not None else "fts", "results": hits}
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except FileNotFoundError as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)

    def find_cognates(
        self,
        word: str,
        lang: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        cleaned = (word or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide `word`."}
        try:
            store = self._get_south_estonian()
            sets = store.gloss_equivalents(cleaned, lang=lang)
            langs = [normalize_language_code(lang)] if lang else store.headword_langs(cleaned)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except FileNotFoundError as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)
        found = [("dictionary", item) for item in sets]
        if self.wordnet.available():
            # An Estonian or English query goes through the words that have it as their gloss.
            seen: set[str] = set()
            starts = [(cleaned, own) for own in langs] or store.gloss_headwords(cleaned)
            for start, own in starts:
                for item in self.wordnet.equivalents(start, own):
                    if item["synset_id"] not in seen:
                        seen.add(item["synset_id"])
                        found.append(("wordnet", item))
        # An Estonian or English query is a meaning, so it cannot anchor the comparison of stems.
        anchor = cleaned if langs else None
        results = []
        own_lang = langs[0] if len(langs) == 1 else None
        for basis, item in found:
            words = {
                row_lang: [w for w in row if row_lang not in langs or normalize_db_text(w) != normalize_db_text(cleaned)]
                for row_lang, row in item["words"].items()
            }
            synonyms = words.pop(own_lang, []) if own_lang else []
            groups: dict[str, Any] = split_by_stem(words, anchor)
            if groups:
                if synonyms:
                    groups["synonyms"] = list(dict.fromkeys(synonyms))
                meaning = item["definitions"].get("et") or next(iter(item["definitions"].values()), "")
                results.append({"meanings": [meaning], "basis": basis, **groups})
        results = merge_sets(results)
        results.sort(key=lambda item: -len(item.get("cognates", {})))
        limit = max(1, min(int(limit), 50))
        return {"word": cleaned, "langs": langs, "total": len(results), "sets": results[:limit]}

    def find_word_combinations(self, word: str, lang: str = "vro", limit: int = 10) -> dict[str, Any]:
        cleaned = (word or "").strip()
        if not cleaned or not tokenize(cleaned):
            return {"error": "missing_parameter", "detail": "Provide `word`."}
        if len(tokenize(cleaned)) > 1:
            return {"error": "invalid_parameter", "detail": "Give one word; the tool finds the words used with it."}
        try:
            code = normalize_language_code(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}

        def lemmatize(words: list[str]) -> dict[str, list[str]]:
            if code not in GIELLA_CAPABILITIES:
                return {}
            found = self.giella.analyze_words(words, lang=code).get("results", {})
            return {item: _lemmas(found[item]["lines"]) for item in words if item in found}

        spellings = _spelling_variants(cleaned)
        analysed = lemmatize(spellings)
        base_forms = next((analysed[item] for item in spellings if analysed.get(item)), [])
        forms = [cleaned, *(form for lemma in base_forms for form in self._paradigm_forms(lemma, code))]
        forms = list(dict.fromkeys(spelling for form in forms for spelling in _spelling_variants(form)))
        try:
            store = self._get_south_estonian()
            signature = store._file_signature()
            cache_key = (signature, code, tuple(forms))
            with self._get_lock():
                found = self._word_combinations.get(cache_key)
                if found is not None:
                    self._word_combinations.move_to_end(cache_key)
            if found is None:
                with store._connection() as conn:
                    background = self._word_background.get(conn, signature, code)
                    found = combinations.combinations(conn, background, forms, code, lemmatize, COMBINATIONS_LIMIT)
                with self._get_lock():
                    self._word_combinations[cache_key] = found
                    while len(self._word_combinations) > COMBINATIONS_KEPT:
                        self._word_combinations.popitem(last=False)
            shown = found["combinations"][:max(1, min(int(limit), COMBINATIONS_LIMIT))]
            found = {**found, "combinations": shown}
        except Exception as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)
        return {"word": cleaned, "lang": code, **({"base_forms": base_forms} if base_forms else {}), **found}

    def _paradigm_forms(self, lemma: str, lang: str) -> list[str]:
        """Every form in the inflection table of a word."""
        def walk(value: Any) -> list[str]:
            if isinstance(value, str):
                return [value]
            items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
            return [form for item in items for form in walk(item)]

        table = self.generate_paradigm(lemma, lang=lang)
        return [lemma, *(form for name, part in table.items() if isinstance(part, dict) and name != "setup"
                         for form in walk(part))]

    def get_word_usage_examples(
        self,
        words: str | list[str],
        lang: str | None = None,
        limit: int = 5,
        max_snippet_chars: int | None = None,
        expand_inflections: bool = False,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        word_list, dropped = _prepare_batch(words, USAGE_CAP)
        per = _per_item_limit(limit, batched=len(word_list) > 1)
        try:
            store = self._get_south_estonian()
            results = {
                w: store.get_word_usage_examples(
                    w,
                    lang=lang,
                    limit=per,
                    max_snippet_chars=max_snippet_chars,
                    expand_inflections=expand_inflections,
                    include_urls=include_urls,
                )
                for w in word_list
            }
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except FileNotFoundError as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)
        out: dict[str, Any] = results
        if dropped:
            out["_dropped"] = dropped
        return out

    def search_corpus(
        self,
        query: str,
        lang: str | None = None,
        mode: str = "hybrid",
        source_slug: str | None = None,
        unit_level: str | None = None,
        include_context: bool = False,
        limit: int = 10,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        cleaned = (query or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide a non-empty `query`."}
        mode_norm = mode.casefold().strip()
        if mode_norm not in ("fts", "vector", "hybrid"):
            return {"error": "invalid_parameter", "detail": "mode must be 'fts', 'vector', or 'hybrid'."}
        try:
            norm_lang = normalize_language_code(lang, default=None) if (lang and lang.strip()) else None
            q_vec = None
            if mode_norm != "fts":
                try:
                    q_vec = self._get_nano().encode_query(cleaned)
                except (FileNotFoundError, ImportError) as exc:
                    if mode_norm == "vector":
                        return {"available": False, "error": "embedding_model_unavailable", "detail": str(exc)}
                    mode_norm = "fts"
            results = self._get_south_estonian().search_corpus(
                cleaned,
                query_vec=q_vec,
                lang=norm_lang,
                mode=mode_norm,
                source_slug=source_slug,
                unit_level=unit_level,
                include_context=include_context,
                limit=limit,
                include_urls=include_urls,
            )
            return {
                "query": cleaned,
                "lang": norm_lang,
                "mode": mode_norm,
                "count": len(results),
                "results": results,
            }
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except FileNotFoundError as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)

    def search_parallel_examples(
        self,
        query: str,
        lang: str | None = None,
        target_lang: str | None = None,
        mode: str = "hybrid",
        origin_filter: str | None = None,
        include_context: bool = False,
        include_low_quality: bool = False,
        limit: int = 10,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        cleaned = (query or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide a non-empty `query`."}
        mode_norm = mode.casefold().strip()
        if mode_norm not in ("fts", "vector", "hybrid"):
            return {"error": "invalid_parameter", "detail": "mode must be 'fts', 'vector', or 'hybrid'."}
        try:
            norm_lang = normalize_language_code(lang, default=None) if (lang and lang.strip()) else None
            q_vec = None
            if mode_norm != "fts":
                try:
                    q_vec = self._get_nano().encode_query(cleaned)
                except (FileNotFoundError, ImportError) as exc:
                    if mode_norm == "vector":
                        return {"available": False, "error": "embedding_model_unavailable", "detail": str(exc)}
                    mode_norm = "fts"
            results = self._get_south_estonian().search_parallel_examples(
                cleaned,
                query_vec=q_vec,
                lang=norm_lang,
                target_lang=target_lang,
                mode=mode_norm,
                origin_filter=origin_filter,
                include_context=include_context,
                include_low_quality=include_low_quality,
                limit=limit,
                include_urls=include_urls,
            )
            return {
                "query": cleaned,
                "lang": norm_lang,
                "target_lang": target_lang,
                "mode": mode_norm,
                "count": len(results),
                "results": results,
            }
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except FileNotFoundError as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)

    def classify_language(
        self,
        text: str,
        context_before: str | None = None,
        context_after: str | None = None,
        source_lang_prior: str | None = None,
        mode: str = "auto",
        document_mode: bool = False,
        top_k: int = 4,
    ) -> dict[str, Any]:
        cleaned = (text or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide non-empty `text`."}
        prior = source_lang_prior.casefold().strip() if source_lang_prior and source_lang_prior.strip() else None
        if prior and prior != "et":
            try:
                prior = normalize_language_code(prior)
            except ValueError as exc:
                return {"error": "invalid_parameter", "detail": str(exc)}
        try:
            if not (self.settings.models_dir / "language_id").is_dir():
                return self._classify_bundled(" ".join(filter(None, (context_before, cleaned, context_after))), top_k)
            clf = self._get_classifier()
            if document_mode:
                return clf.classify_document(cleaned, source_lang_prior=prior, top_k=top_k)
            return clf.classify(
                cleaned,
                context_before=context_before,
                context_after=context_after,
                source_lang_prior=prior,
                mode=mode,
                top_k=top_k,
            )
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except (FileNotFoundError, ImportError) as exc:
            return {"available": False, "error": "language_id_model_unavailable", "detail": str(exc)}

    @staticmethod
    def _classify_bundled(text: str, top_k: int) -> dict[str, Any]:
        ranked = langid.load().identify(text)
        if not ranked:
            return {"error": "invalid_parameter", "detail": "The text has no words."}
        return {
            "language": ranked[0][0],
            "confidence": round(ranked[0][1], 3),
            "ranked": {label: round(p, 3) for label, p in ranked[: max(1, min(int(top_k), 24))]},
            "model": "south-estonian-langid",
        }

    def check_purity(
        self,
        text: str,
        lang: str = "vro",
        detail: bool = False,
        limit: int = 100,
    ) -> dict[str, Any]:
        if not (text or "").strip():
            return {"error": "missing_parameter", "detail": "Provide non-empty `text`."}
        try:
            canon_lang, linter = self._get_linter(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except FileNotFoundError as exc:
            return {"available": False, "error": "leakage_rules_unavailable", "detail": str(exc)}

        def recognized(words: list[str]) -> set[str] | None:
            if "analyzer" not in GIELLA_CAPABILITIES.get(canon_lang, ()):
                return None
            analysis = self.giella.analyze_words(words, lang=canon_lang)
            if not analysis.get("available"):
                return None
            return {word for word, item in analysis["results"].items() if item["recognized"]}

        def from_store(method: str, **options: Any) -> Any:
            def query(words: list[str]) -> set[str] | None:
                try:
                    return getattr(self._get_south_estonian(), method)(words, **options)
                except FileNotFoundError:
                    return None

            return query

        return purity.check_text(
            text, canon_lang, linter, recognized,
            from_store("attested_words", lang=canon_lang), from_store("estonian_words"),
            limit=_output_limit(limit, default=100, maximum=500), detail=detail,
        )

    def translate_mt(
        self,
        text: str,
        source_lang: str = "vro",
        target_lang: str = "et",
        backend: str = "auto",
    ) -> dict[str, Any]:
        cleaned = (text or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide non-empty `text`."}
        mode = (backend or "auto").strip().lower()
        if mode not in {"auto", "api", "local"}:
            return {
                "error": "invalid_parameter",
                "detail": "backend must be 'auto', 'api', or 'local'.",
            }

        src_norm = (source_lang or "vro").strip().lower()
        tgt_norm = (target_lang or "et").strip().lower()
        if tgt_norm in {"seto", "setu"}:
            return {
                "error": "unsupported_direction",
                "detail": (
                    "Neural MT cannot translate INTO Seto (seto target is disallowed). "
                    "Supported directions: vro <-> et/en/fi/ru/hu/lv/no, and seto -> et/en/fi/ru/hu/lv/no."
                ),
            }

        is_seto_source = src_norm in {"seto", "setu"}

        def _run_local() -> dict[str, Any]:
            res = self._get_mt().translate(cleaned, source_lang=source_lang, target_lang=target_lang)
            res["backend"] = "local_smugri_fp16"
            return res

        def _run_api() -> dict[str, Any]:
            api_res = self.neurotolge.translate(cleaned, source_lang=source_lang, target_lang=target_lang)
            if "error" in api_res:
                return api_res
            return {
                "source_lang": source_lang,
                "target_lang": target_lang,
                "backend": "neurotolge_api",
                "translated_text": api_res.get("text") or "",
            }

        if mode == "local" or is_seto_source:
            if mode == "api" and is_seto_source:
                return {
                    "error": "unsupported_direction",
                    "detail": "Neurotõlge API does not support 'seto' source directly; use backend='auto' or 'local'.",
                }
            try:
                return _run_local()
            except ValueError as exc:
                return {"error": "unsupported_direction", "detail": str(exc)}
            except (FileNotFoundError, ImportError) as exc:
                return {"available": False, "error": "mt_model_unavailable", "detail": str(exc)}

        api_res = _run_api()
        if "error" not in api_res or mode == "api":
            return api_res

        if api_res.get("error") == "unsupported_translation_pair":
            return api_res

        try:
            local_res = _run_local()
            local_res["fallback_from"] = "neurotolge_api"
            local_res["fallback_used"] = True
            local_res["api_error"] = api_res.get("error")
            return local_res
        except ValueError as exc:
            return {"error": "unsupported_direction", "detail": str(exc)}
        except (FileNotFoundError, ImportError):
            return api_res

    def _available_topics_for_lang(self, canon_lang: str) -> list[str]:
        lang_dir = self.settings.resources_dir / canon_lang
        return [
            topic
            for topic, fname in CANONICAL_RESOURCE_TOPICS.items()
            if (lang_dir / fname).exists()
        ]

    def get_grammar_resource(self, lang: str = "vro", topic: str = "overview") -> dict[str, Any]:
        try:
            canon_lang = normalize_language_code(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        topic_key = (topic or "overview").casefold().strip()
        filename = RESOURCE_TOPICS.get(topic_key)
        if filename is None:
            return {
                "error": "invalid_topic",
                "lang": canon_lang,
                "topic": topic,
                "valid_topics": list(CANONICAL_RESOURCE_TOPICS),
                "available_topics": self._available_topics_for_lang(canon_lang),
            }
        path = self.settings.resources_dir / canon_lang / filename
        if not path.exists():
            return {
                "available": False,
                "error": "resource_not_found",
                "lang": canon_lang,
                "topic": topic_key,
                "available_topics": self._available_topics_for_lang(canon_lang),
                "path": str(path),
            }
        canon_topic = _RESOURCE_TOPIC_BY_FILE[filename]
        return {
            "lang": canon_lang,
            "topic": canon_topic,
            "uri": f"southestonian://language/{canon_lang}/{canon_topic}",
            "filename": filename,
            "content": path.read_text(encoding="utf-8"),
        }

    def get_language_stats(self, lang: str | None = None) -> dict[str, Any]:
        try:
            return self._get_south_estonian().get_language_stats(lang=lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        except FileNotFoundError as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)

    def word_exists_in_bag(
        self,
        words: str | list[str],
        *,
        lang: str | None = None,
        include_languages: bool = False,
    ) -> dict[str, Any]:
        items, dropped = _prepare_batch(words, EXISTS_CAP)
        try:
            rows = self._get_south_estonian().word_exists_in_bag_many(
                items,
                lang=lang,
                include_languages=include_languages,
            )
        except Exception as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)

        if include_languages:
            out: dict[str, Any] = {
                original: {
                    "total_count": int(result.get("total_count", 0)),
                    "languages": list(result.get("languages") or []),
                }
                for original, result in rows.items()
            }
        else:
            out = {
                original: int(result.get("total_count", 0))
                for original, result in rows.items()
            }
        if dropped:
            out["_dropped"] = dropped
        return out

    def count_text(self, text: str) -> dict[str, int]:
        return _count_text(text)

    def find_unknown_words(
        self,
        text: str,
        *,
        lang: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        try:
            return self._get_south_estonian().find_unknown_words(text, lang=lang, limit=limit)
        except Exception as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)

    def find_unrecognized_words(
        self,
        text: str,
        prefilter: bool = False,
        limit: int = 50,
        lang: str = "vro",
        prefilter_lang: str | None = None,
    ) -> dict[str, Any]:
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        max_rows = _output_limit(limit)
        eff_prefilter_lang = prefilter_lang if prefilter_lang is not None else canon_lang
        tokens = tokenize(text)
        counts: dict[str, int] = {}
        first_seen: dict[str, str] = {}
        for token in tokens:
            normalised = normalize_db_text(token)
            if not normalised:
                continue
            counts[normalised] = counts.get(normalised, 0) + 1
            first_seen.setdefault(normalised, token)

        known: set[str] = set()
        if prefilter and counts:
            try:
                known = self._get_south_estonian().known_words_in_bag(
                    counts.keys(),
                    lang=eff_prefilter_lang,
                )
            except ValueError as exc:
                return {"error": "invalid_parameter", "detail": str(exc)}
            except Exception as exc:
                return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)

        candidate_keys = [
            key
            for key in sorted(counts, key=lambda item: (-counts[item], item))
            if key not in known
        ]
        if not candidate_keys:
            return {"unrecognized": [], "checked": 0, "prefiltered": prefilter, "lang": canon_lang}

        candidate_surfaces = [first_seen[key] for key in candidate_keys]
        analysis = self.giella.analyze_words(candidate_surfaces, lang=canon_lang)
        if not analysis.get("available"):
            analysis.update(
                {
                    "checked": len(candidate_surfaces),
                    "unrecognized": [],
                    "prefiltered": prefilter,
                    "lang": canon_lang,
                }
            )
            return analysis

        results = analysis.get("results", {})
        unrecognized = [
            surface
            for surface in candidate_surfaces
            if not results.get(surface, {}).get("recognized", False)
        ]
        return {
            "unrecognized": unrecognized[:max_rows],
            "checked": len(candidate_surfaces),
            "prefiltered": prefilter,
            "lang": canon_lang,
        }

    def lint_text(
        self,
        text: str,
        *,
        lang: str = "vro",
        checks: list[str] | None = None,
        detail: bool = False,
        limit: int = 25,
    ) -> dict[str, Any]:
        """Run a low-context or detailed multi-check lint pass over a South Estonian text."""
        cleaned = (text or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide non-empty `text`."}
        try:
            canon_lang = normalize_language_code(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}

        valid_checks = ("purity", "unknown", "spell", "grammar", "analyzer")
        giella_check_cap = {"spell": "speller", "grammar": "grammar", "analyzer": "analyzer"}
        lang_caps = set(GIELLA_CAPABILITIES.get(canon_lang, ()))
        if checks is None:
            if canon_lang in GIELLA_CAPABILITIES:
                requested = ["purity", "unknown", "spell", "grammar"]
            else:
                requested = ["purity", "unknown"]
        else:
            requested = []
            for item in checks:
                key = str(item).casefold().strip()
                if key not in valid_checks:
                    return {
                        "error": "invalid_parameter",
                        "detail": f"Unsupported check {item!r}. Expected subset of: {', '.join(valid_checks)}.",
                    }
                if key not in requested:
                    requested.append(key)

        max_items = _output_limit(limit, default=25, maximum=200)
        finding_cap = _finding_limit(min(max_items, FINDING_LIMIT_MAX))

        out: dict[str, Any] = {
            "lang": canon_lang,
            "stats": _count_text(cleaned),
            "checks_run": [],
        }
        skipped: dict[str, str] = {}

        # Spelling and grammar run in programs of their own, so they can work while the other checks run here.
        started = {
            check: self._lint_pool.submit(run, cleaned, lang=canon_lang, limit=finding_cap)
            for check, run in (("spell", self.spellcheck), ("grammar", self.grammar_check))
            if check in requested and giella_check_cap[check] in lang_caps
        }

        for check in requested:
            required_cap = giella_check_cap.get(check)
            if required_cap is not None and required_cap not in lang_caps:
                supported = [
                    lcode for lcode, caps in GIELLA_CAPABILITIES.items() if required_cap in caps
                ]
                skipped[check] = (
                    f"GiellaLT {check} check is not available for {canon_lang} "
                    f"(supported for: {', '.join(supported)})."
                )
                continue

            if check == "purity":
                res = self.check_purity(cleaned, lang=canon_lang, detail=detail, limit=max_items)
                out["checks_run"].append("purity")
                if res.get("error"):
                    out["purity"] = res
                else:
                    out["language"] = res["language"]
                    out["purity_flagged"] = (
                        res["flagged"] if detail else [item["word"] for item in res["flagged"]]
                    )

            elif check == "unknown":
                res = self.find_unknown_words(cleaned, lang=canon_lang, limit=max_items)
                out["checks_run"].append("unknown")
                if res.get("error"):
                    out["unknown"] = res
                else:
                    out["unknown_words"] = res.get("unknown", [])

            elif check == "spell":
                res = started["spell"].result()
                out["checks_run"].append("spell")
                if res.get("available") is False or res.get("error"):
                    out["spell"] = res
                elif detail:
                    out["spell"] = res
                else:
                    out["spell_unknown"] = [item["word"] for item in res.get("unknown", [])]
                    if res.get("total_unknown", 0) > res.get("returned", 0):
                        out["spell_total_unknown"] = res["total_unknown"]

            elif check == "grammar":
                res = started["grammar"].result()
                out["checks_run"].append("grammar")
                if res.get("available") is False or res.get("error"):
                    out["grammar"] = res
                elif detail:
                    out["grammar"] = res
                else:
                    out["grammar_errors"] = [
                        {"word": e["word"], "code": e["code"], "suggestions": e.get("suggestions", [])[:2]}
                        for e in res.get("errors", [])
                    ]
                    if res.get("total_errors", 0) > res.get("returned", 0):
                        out["grammar_total_errors"] = res["total_errors"]

            elif check == "analyzer":
                res = self.find_unrecognized_words(cleaned, lang=canon_lang, prefilter=False, limit=max_items)
                out["checks_run"].append("analyzer")
                if res.get("available") is False or res.get("error"):
                    out["analyzer"] = res
                else:
                    out["unrecognized_words"] = res.get("unrecognized", [])

        if skipped:
            out["skipped_checks"] = skipped
        return out

    def analyze_word(
        self, words: str | list[str], *, lang: str = "vro", hyphenate: bool = False,
    ) -> dict[str, Any]:
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        items, dropped = _prepare_batch(words, ANALYZE_CAP)
        result = self.giella.analyze_words(items, lang=canon_lang)
        if not result.get("available"):
            return result
        raw_results = result.get("results", {})
        out: dict[str, Any] = {}
        for item in items:
            lines = raw_results.get(item, {}).get("lines", [])
            out[item] = [
                parts[1]
                for line in lines
                if not line.rstrip().endswith("+?")
                if len(parts := line.split("\t")) >= 2
            ]
        if hyphenate:
            out["_hyphenation"] = self.giella.hyphenate(items, lang=canon_lang) or {
                "error": "The hyphenator is not installed. Run `south-estonian-mcp setup --giella`."
            }
        if dropped:
            out["_dropped"] = dropped
        return out

    def suggest_correction(
        self,
        form: str,
        *,
        lang: str = "vro",
    ) -> dict[str, Any]:
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        try:
            result = self.correction_suggester.suggest_correction(form, lang=canon_lang)
        except (FileNotFoundError, sqlite3.Error) as exc:
            return self._db_unavailable("south_estonian", self.settings.south_estonian_db, exc)
        if result.get("valid") is not False:
            return result
        try:
            bag_entry = self._get_south_estonian().word_exists_in_bag_many([form], lang=canon_lang).get(form, {})
        except Exception:
            return result
        seen = int(bag_entry.get("total_count", 0)) > 0
        result["seen_in_word_bag"] = seen
        if seen:
            result["note"] = (
                "Not analyzer-confirmed, but present in the word bag; "
                "word-bag presence means seen, not necessarily standard."
            )
        return result

    def convert_estonian_forms(
        self,
        words: str | list[str],
        *,
        lang: str = "vro",
        limit: int = 3,
    ) -> dict[str, Any]:
        """Estonian word form -> same-category South Estonian form(s).

        Vabamorf analyses the Estonian form (lemma + case/person), the dictionary
        maps the Estonian lemma to South Estonian lemmas via exact `et` glosses,
        GiellaLT generates the matching form, and corpus frequency ranks results.
        """
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        status = estonian_morph.availability()
        if not status["available"]:
            return {"error": "estonian_analyzer_unavailable", **status}
        word_list, dropped = _prepare_batch(words, CONVERT_CAP)
        per_word = max(1, min(int(limit), 10))

        readings = {word: estonian_morph.analyze(word) for word in word_list}
        et_lemmas = sorted({r["lemma"] for rs in readings.values() for r in rs})
        store = self._get_south_estonian()
        se_lemmas: dict[str, list[str]] = {}
        if et_lemmas:
            found = store.lookup_words(
                et_lemmas, lang=canon_lang, target_lang="et",
                include_inflections=False, include_examples=False, limit=15,
            )
            for et_lemma in et_lemmas:
                se_lemmas[et_lemma] = _south_estonian_lemmas(et_lemma, found.get(et_lemma, []))

        # (word, et reading, se lemma, giella tags) for every combination worth generating.
        jobs: list[tuple[str, dict[str, str], str, str]] = []
        for word, rs in readings.items():
            for reading in rs:
                for tags in estonian_morph.giella_tags(reading["pos"], reading["form"]):
                    for se_lemma in se_lemmas.get(reading["lemma"], [])[:6]:
                        jobs.append((word, reading, se_lemma, tags))
        generated: dict[str, list[str]] = {}
        if jobs:
            gen = self.giella.generate_many([f"{lemma}+{tags}" for _, _, lemma, tags in jobs], lang=canon_lang)
            if not gen.get("available"):
                return gen
            generated = gen.get("results", {})
        all_forms = sorted({f for forms in generated.values() for f in forms})
        freq = (
            {w: info["total_count"] for w, info in store.word_exists_in_bag_many(all_forms, lang=canon_lang).items()}
            if all_forms else {}
        )

        out: dict[str, Any] = {}
        for word, rs in readings.items():
            if not rs:
                out[word] = {"error": "not_recognized_as_estonian"}
                continue
            forms: dict[str, dict[str, Any]] = {}
            for w, reading, se_lemma, tags in jobs:
                if w != word:
                    continue
                for form in generated.get(f"{se_lemma}+{tags}", []):
                    forms.setdefault(form, {"form": form, "lemma": se_lemma, "tags": tags, "freq": freq.get(form, 0)})
            ranked = sorted(forms.values(), key=lambda f: -f["freq"])
            if ranked and ranked[0]["freq"] > 0:
                # Never-attested forms of rare synonyms are noise once an attested form exists.
                ranked = [f for f in ranked if f["freq"] > 0]
            item: dict[str, Any] = {
                "estonian": [f"{r['lemma']} {r['pos']} {r['form']}".strip() for r in rs],
                "forms": ranked[:per_word],
            }
            if not forms:
                supported = any(estonian_morph.giella_tags(r["pos"], r["form"]) for r in rs)
                candidates = sorted({l for r in rs for l in se_lemmas.get(r["lemma"], [])})
                item["note"] = (
                    "no South Estonian lemma with this exact Estonian gloss" if not candidates
                    else "GiellaLT could not generate this form for the candidate lemmas" if supported
                    else "unsupported word class or form; use the lemmas with generate_paradigm"
                )
                if candidates:
                    item["lemmas"] = candidates[:6]
            out[word] = item
        if dropped:
            out["_dropped"] = dropped
        return out

    def generate_forms(
        self,
        lemma: str,
        tags: str | None = None,
        *,
        lang: str = "vro",
    ) -> dict[str, Any]:
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        result = self.giella.generate_forms(lemma, tags=tags, lang=canon_lang)
        if not result.get("available"):
            return result
        out: dict[str, Any] = {"forms": result["forms"]}
        if not result["forms"]:
            out["note"] = (
                "No form for this lemma and tag string. Tags need the part of speech, e.g. `N+Sg+Ine`; "
                "`generate_paradigm` lists all forms without tags."
            )
        return out

    def generate_paradigm(
        self,
        lemma: str,
        pos: str | None = None,
        *,
        lang: str = "vro",
    ) -> dict[str, Any]:
        """Generate a full inflection/conjugation table for a lemma in one FST pass."""
        cleaned = (lemma or "").strip()
        if not cleaned:
            return {"error": "missing_parameter", "detail": "Provide a non-empty `lemma`."}
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}

        pos_map = {
            "n": "N",
            "noun": "N",
            "a": "A",
            "adj": "A",
            "adjective": "A",
            "v": "V",
            "verb": "V",
        }
        resolved_pos: str | None = None
        if pos is not None:
            resolved_pos = pos_map.get(str(pos).strip().casefold())
            if resolved_pos is None:
                return {
                    "error": "invalid_parameter",
                    "detail": f"Unsupported pos {pos!r}. Expected 'N' (noun), 'A' (adjective), or 'V' (verb).",
                }

        resolved_lemma = cleaned
        if resolved_pos is None:
            analysis = self.giella.analyze_words([cleaned], lang=canon_lang)
            if analysis.get("available"):
                lines = analysis.get("results", {}).get(cleaned, {}).get("lines", [])
                best: tuple[int, str, str] | None = None
                for line in lines:
                    if line.rstrip().endswith("+?"):
                        continue
                    parts = line.split("\t")
                    if len(parts) < 2:
                        continue
                    tags = parts[1].split("+")
                    if len(tags) < 2 or tags[1] not in ("N", "A", "V"):
                        continue
                    cand_lemma, cand_pos = tags[0], tags[1]
                    is_guess = "+Guess+" in parts[1]
                    is_exact = cand_lemma.casefold() == cleaned.casefold()
                    rank = (1 if is_guess else 0, 0 if is_exact else 1)
                    if best is None or rank < (best[0] // 2, best[0] % 2):
                        best = (rank[0] * 2 + rank[1], cand_lemma, cand_pos)
                if best is not None:
                    resolved_lemma, resolved_pos = best[1], best[2]

        if resolved_pos is None:
            resolved_pos = "V" if cleaned.casefold().endswith(("ma", "mä")) else "N"

        cases = ("Nom", "Gen", "Par", "Ill", "Ine", "Ela", "All", "Ade", "Abl", "Tra", "Ter", "Ess", "Abe", "Com")
        persons = ("Sg1", "Sg2", "Sg3", "Pl1", "Pl2", "Pl3")

        slot_specs: list[tuple[str, str, str]] = []
        if resolved_pos in ("N", "A"):
            for case in cases:
                slot_specs.append(("singular", case, f"{resolved_lemma}+{resolved_pos}+Sg+{case}"))
            for case in cases:
                slot_specs.append(("plural", case, f"{resolved_lemma}+{resolved_pos}+Pl+{case}"))
            if resolved_pos == "A":
                slot_specs.extend(
                    [
                        ("comparison", "CompSgNom", f"{resolved_lemma}+A+Comp+Sg+Nom"),
                        ("comparison", "CompSgGen", f"{resolved_lemma}+A+Comp+Sg+Gen"),
                        ("comparison", "SuperlSgNom", f"{resolved_lemma}+A+Superl+Sg+Nom"),
                    ]
                )
        else:
            slot_specs.extend(
                [
                    ("non_finite", "Inf", f"{resolved_lemma}+V+Inf"),
                    ("non_finite", "Sup_mA", f"{resolved_lemma}+V+Inf/mA"),
                    ("non_finite", "Sup_mA", f"{resolved_lemma}+V+Ma"),
                    ("non_finite", "ActPrfPrc", f"{resolved_lemma}+V+Act+PrfPrc"),
                    ("non_finite", "PssPrfPrc", f"{resolved_lemma}+V+Pss+PrfPrc"),
                ]
            )
            for p in persons:
                slot_specs.append(("present", p, f"{resolved_lemma}+V+Act+Ind+Prs+{p}"))
            for p in persons:
                slot_specs.append(("past", p, f"{resolved_lemma}+V+Act+Ind+Prt+{p}"))
            for p in persons:
                slot_specs.append(("conditional", p, f"{resolved_lemma}+V+Act+Cond+Prs+{p}"))
            slot_specs.extend(
                [
                    ("imperative", "Sg2", f"{resolved_lemma}+V+Act+Imprt+Sg2"),
                    ("imperative", "Pl2", f"{resolved_lemma}+V+Act+Imprt+Pl2"),
                    ("connegative", "IndConNeg", f"{resolved_lemma}+V+Act+Ind+ConNeg"),
                    ("passive", "Prs", f"{resolved_lemma}+V+Pss+Ind+Prs"),
                    ("passive", "Prt", f"{resolved_lemma}+V+Pss+Ind+Prt"),
                ]
            )

        gen = self.giella.generate_many([q for _, _, q in slot_specs], lang=canon_lang)
        if not gen.get("available"):
            return gen

        results = gen.get("results", {})
        sections: dict[str, dict[str, list[str]]] = {}
        total_forms = 0
        for section, slot, query in slot_specs:
            forms = results.get(query, [])
            if not forms:
                continue
            bucket = sections.setdefault(section, {}).setdefault(slot, [])
            for form in forms:
                if form not in bucket:
                    bucket.append(form)
                    total_forms += 1

        out: dict[str, Any] = {
            "lemma": resolved_lemma,
            "pos": resolved_pos,
            "lang": canon_lang,
            "form_count": total_forms,
        }
        out.update(sections)
        return out

    def spellcheck(self, text: str, *, lang: str = "vro", limit: int | None = None) -> dict[str, Any]:
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        result = self.giella.spellcheck(text, lang=canon_lang, limit=_finding_limit(limit))
        if not result.get("available"):
            return result
        unknown = [
            {"word": item["word"], "suggestions": [form for form, _ in item["suggestions"][:SUGGESTION_LIMIT]]}
            for item in result["unknown"]
        ]
        return {"unknown": unknown, "returned": len(unknown), "total_unknown": result["total_unknown"]}

    def grammar_check(self, text: str, *, lang: str = "vro", limit: int | None = None) -> dict[str, Any]:
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"error": "invalid_parameter", "detail": str(exc)}
        result = self.giella.grammar_check(text, lang=canon_lang)
        if not result.get("available"):
            return result
        errors = list(result["findings"])
        divvun = result.get("divvun", {})
        # When native Divvun runs directly, findings is empty and Divvun supplies all errors.
        # When both exist, keep any non-overlapping findings from Divvun.
        errors += [
            item for item in _parse_grammar_lines(divvun.get("lines", []), text)
            if not any(item["span"][0] < e["span"][1] and e["span"][0] < item["span"][1] for e in result["findings"])
        ]
        errors.sort(key=lambda item: item["span"])
        shown = errors[:_finding_limit(limit)]
        out: dict[str, Any] = {
            "errors": [{**item, "suggestions": item["suggestions"][:SUGGESTION_LIMIT]} for item in shown],
            "total_errors": len(errors),
            "returned": len(shown),
        }
        if rules := {item["code"] for item in shown} & REASONS.keys():
            out["rules"] = {
                code: {"reason": REASONS[code], "experimental": code not in PROVEN[canon_lang]} for code in sorted(rules)
            }
        if divvun.get("error"):
            out["note"] = f"The native GiellaLT Divvun checker for {canon_lang} did not run (used FST fallback): {divvun['error']}"
        return out

    def check_setup(self) -> dict[str, Any]:
        model_checks = {
            "voyage_4_nano": self._dir_availability(
                "voyage_4_nano",
                self.settings.models_dir / "voyage_4_nano",
                ("config.json", "model.safetensors"),
            ),
            "mt_smugri_fp16": self._dir_availability(
                "mt_smugri_fp16",
                self.settings.models_dir / "mt_smugri_fp16",
                ("config.json", "model.safetensors"),
            ),
        }
        resources_ok = all(
            (self.settings.resources_dir / lcode / fname).exists()
            for lcode in SOUTH_ESTONIAN_LANGS
            for fname in CORE_RESOURCE_TOPICS.values()
        )
        rules_ok = all(
            (self.settings.rules_dir / f"{lcode}-leakage-rules.json").exists()
            for lcode in SOUTH_ESTONIAN_LANGS
        )
        detailed = {
            "databases": {
                "south_estonian": self._libsql_availability(
                    "south_estonian",
                    self.settings.south_estonian_db,
                    {
                        "dict_entries": {"id", "lang", "headword", "lookup_key"},
                        "corpus_units": {"id", "unit_id", "lang", "text", "orig_vec"},
                        "corpus_translations": {"id", "lang", "translated_text", "tr_vec"},
                    },
                ),
            },
            "optional_models": {
                name: info if info["available"] else {
                    "available": False, "install": f"south-estonian-mcp setup --{option}", "path": info["path"],
                }
                for (name, info), option in zip(model_checks.items(), ("semantic", "mt"), strict=True)
            },
            "giella": self.giella.availability(),
            "estonian_morph": {"vabamorf": estonian_morph.availability()},
            "assets": {
                "resources": {"available": resources_ok, "path": str(self.settings.resources_dir)},
                "rules": {"available": rules_ok, "path": str(self.settings.rules_dir)},
            },
        }
        compact = self._compact_setup(detailed)
        compact["assets"]["wordnet"] = self.wordnet.available()
        compact["giella_languages"] = {
            lcode: {
                cap: (True if info.get("available") else info)
                for cap, info in caps.items()
            }
            for lcode, caps in self.giella.availability_by_language().items()
        }
        compact["corpus_policy"] = CORPUS_POLICY_ID
        return compact

    @classmethod
    def _libsql_availability(
        cls,
        name: str,
        path: Any,
        required_schema: dict[str, set[str]],
    ) -> dict[str, Any]:
        path_obj = Path(path)
        if not path_obj.exists():
            return cls._db_unavailable(name, path_obj, FileNotFoundError(f"missing database: {path_obj}"))
        try:
            with closing(libsql.connect(str(path_obj))) as conn:
                for table, required_columns in required_schema.items():
                    row = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE name = ? LIMIT 1",
                        (table,),
                    ).fetchone()
                    if row is None:
                        raise RuntimeError(f"missing required table: {table}")
                    columns = {item[1] for item in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                    missing = sorted(required_columns - columns)
                    if missing:
                        raise RuntimeError(f"{table} missing required column(s): {', '.join(missing)}")
                first_table = next(iter(required_schema))
                conn.execute(f"SELECT 1 FROM {first_table} LIMIT 1").fetchone()
        except Exception as exc:
            return cls._db_unavailable(name, path_obj, exc)
        return {"available": True, "path": str(path_obj)}

    @staticmethod
    def _dir_availability(name: str, path: Path, required_files: tuple[str, ...]) -> dict[str, Any]:
        missing = [fname for fname in required_files if not (path / fname).exists()]
        if not path.exists() or missing:
            return {
                "available": False,
                "error": f"{name}_unavailable",
                "path": str(path),
                "missing": missing,
            }
        return {"available": True, "path": str(path)}

    @staticmethod
    def _db_unavailable(name: str, path: Any, exc: Exception) -> dict[str, Any]:
        return {
            "available": False,
            "error": f"{name}_db_unavailable",
            "database": name,
            "path": str(path),
            "reason": str(exc),
            "setup_hint": (
                "Run `south-estonian-mcp setup` to download the dataset and the GiellaLT files."
            ),
        }

    @staticmethod
    def _compact_setup(detailed: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        compact: dict[str, dict[str, Any]] = {}
        for group, items in detailed.items():
            compact[group] = {}
            for name, info in items.items():
                compact[group][name] = True if info.get("available") else info
        return compact
