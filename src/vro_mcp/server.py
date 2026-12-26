from __future__ import annotations

import functools
import inspect
import os
import sys
from collections.abc import Callable
from typing import Any, Literal

from .config import load_settings
from .output import DEFAULT_MAX_CHARS, dumps, fit
from .south_estonian_wordnet import WordNetRelation
from .tools import VroTools


settings = load_settings()
tools = VroTools(settings)

SouthEstonianLang = Literal["vro", "seto", "mulgi", "tartu", "leivu", "lutsi", "kraasna"]
GiellaLang = Literal["vro", "mulgi", "seto"]
TargetLang = Literal["et", "en", "lv"]
SearchMode = Literal["fts", "vector", "hybrid"]
LintCheck = Literal["purity", "unknown", "spell", "grammar", "analyzer"]
GrammarTopic = Literal[
    "overview",
    "nouns",
    "verbs",
    "vocabulary",
    "sources",
    "guide",
    "pronouns",
    "comparison",
    "numerals",
    "inflection-tables",
    "paradigms",
]
MTBackend = Literal["auto", "api", "local"]
ClassifierMode = Literal["auto", "standalone", "context"]


def _read_resource(relative_path: str) -> str:
    rel = relative_path.removeprefix("resources/")
    return (settings.resources_dir / rel).read_text(encoding="utf-8")


def _mcp_path_from_env() -> str:
    path = os.getenv("MCP_PATH", "/mcp").strip()
    if not path:
        return "/mcp"
    if not path.startswith("/"):
        path = f"/{path}"
    return path if path.endswith("/mcp") else f"{path.rstrip('/')}/mcp"


def _allowed_hosts_from_env() -> list[str] | None:
    """Host names `serve` answers to; None accepts any.

    Without this check a website can point its own domain at 127.0.0.1 and call
    the tools from a visitor's browser (DNS rebinding).
    """
    if value := os.getenv("MCP_ALLOWED_HOSTS", "").strip():
        return [host.strip() for host in value.split(",") if host.strip()]
    if os.getenv("HOST", "127.0.0.1") in {"127.0.0.1", "localhost", "::1"}:
        return [host + port for host in ("127.0.0.1", "localhost", "[::1]") for port in ("", ":*")]
    return None


def create_server(allowed_hosts: list[str] | None = None) -> Any:
    security: Any = None
    if allowed_hosts:
        from mcp.server.transport_security import TransportSecuritySettings

        security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed_hosts,
            allowed_origins=[f"{scheme}://{host}" for scheme in ("http", "https") for host in allowed_hosts],
        )

    try:
        from mcp.types import ToolAnnotations

        readonly_local: Any = ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        )
        readonly_network: Any = ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=True,
        )
    except ImportError:
        readonly_local = None
        readonly_network = None

    try:
        from mcp.server.fastmcp import FastMCP

        # stateless_http lets the server run on serverless platforms where each
        # request may land on a fresh container. MCP_PATH (e.g. "/<random>/mcp")
        # keeps the public URL unguessable when hosted; it defaults to "/mcp" for
        # local use and is ignored entirely by the default stdio transport.
        mcp: Any = FastMCP(
            "south-estonian-mcp",
            host="0.0.0.0",
            stateless_http=True,
            streamable_http_path=_mcp_path_from_env(),
            transport_security=security,
        )
    except ImportError:
        try:
            from mcp.server.mcpserver import MCPServer
        except ImportError as exc:
            raise RuntimeError(
                "Python package 'mcp' is required. Run: pip install south-estonian-mcp"
            ) from exc

        class _CompatMCPServer(MCPServer):
            def streamable_http_app(self, **kwargs: Any) -> Any:
                kwargs.setdefault("host", "0.0.0.0")
                kwargs.setdefault("stateless_http", True)
                kwargs.setdefault("streamable_http_path", _mcp_path_from_env())
                kwargs.setdefault("transport_security", security)
                return super().streamable_http_app(**kwargs)

        mcp = _CompatMCPServer("south-estonian-mcp")

    def _tool(*, network: bool = False, capped: bool = False) -> Callable[[Callable[..., dict[str, Any]]], Any]:
        """Register a tool that answers with compact JSON text.

        `capped` tools get a `max_chars` argument and drop whole results, never
        parts of one, when the answer is longer.
        """

        def register(function: Callable[..., dict[str, Any]]) -> Any:
            @functools.wraps(function)
            def run(*args: Any, **kwargs: Any) -> str:
                max_chars = kwargs.pop("max_chars", DEFAULT_MAX_CHARS)
                result = function(*args, **kwargs)
                return fit(result, max(1000, int(max_chars))) if capped else dumps(result)

            signature = inspect.signature(function, eval_str=True)
            parameters = list(signature.parameters.values())
            if capped:
                parameters.append(inspect.Parameter(
                    "max_chars", inspect.Parameter.KEYWORD_ONLY, default=DEFAULT_MAX_CHARS, annotation=int,
                ))
            run.__signature__ = signature.replace(parameters=parameters, return_annotation=str)  # type: ignore[attr-defined]
            run.__annotations__ = {item.name: item.annotation for item in parameters} | {"return": str}
            del run.__wrapped__
            annotations = readonly_network if network else readonly_local
            return mcp.tool(annotations=annotations, structured_output=False)(run)

        return register

    @mcp.resource(
        "vro://grammar/noun-cases",
        name="Võro Noun Cases",
        description=(
            "Markdown reference for Võro noun/adjective/numeral/pronoun "
            "declension, case endings, number formation, and orthography notes."
        ),
        mime_type="text/markdown",
    )
    def noun_cases() -> str:
        return _read_resource("resources/noun-cases.md")

    @mcp.resource(
        "vro://grammar/verb-conjugation",
        name="Võro Verb Conjugation",
        description=(
            "Markdown reference for Võro verb conjugation, moods, tenses, "
            "person/number endings, voice, negation, and non-finite forms."
        ),
        mime_type="text/markdown",
    )
    def verb_conjugation() -> str:
        return _read_resource("resources/verb-conjugation.md")

    @mcp.resource(
        "vro://grammar/orthography-and-standard",
        name="Võro Orthography and Standard Language",
        description=(
            "Markdown reference for the Võro writing system (alphabet, glottal "
            "stop q, palatalization, high õ, length spelling, negation spelling) "
            "and Võro Institute standard-language orientation, with a "
            "distinctive-vocabulary list versus Estonian."
        ),
        mime_type="text/markdown",
    )
    def orthography_and_standard() -> str:
        return _read_resource("resources/orthography-and-standard.md")

    @mcp.resource(
        "vro://guide/translator-prompt",
        name="Võro Translator Prompt",
        description=(
            "Markdown translator/post-editor prompt and workflow for producing "
            "Võro text: constraints, quality goals, the reference resources, and "
            "a step-by-step workflow that uses these MCP tools."
        ),
        mime_type="text/markdown",
    )
    def translator_prompt() -> str:
        return _read_resource("resources/vro-translator-prompt.md")

    @mcp.resource(
        "southestonian://language/{lang}/{topic}",
        name="South Estonian Language Guides",
        description=(
            "Standardized Markdown grammar, inflection, and translator guides for "
            "South Estonian languages (vro, seto, mulgi, tartu, leivu, lutsi, kraasna). "
            "Topics: overview, nouns, verbs, vocabulary, sources, guide, pronouns, "
            "comparison, numerals, inflection-tables, paradigms."
        ),
        mime_type="text/markdown",
    )
    def south_estonian_resource(lang: str, topic: str) -> str:
        res = tools.get_grammar_resource(lang=lang, topic=topic)
        if "content" not in res:
            raise ValueError(res.get("detail") or res.get("error") or "Resource not found.")
        return res["content"]

    @_tool(capped=True)
    def lookup_words(
        words: str | list[str],
        lang: SouthEstonianLang | None = None,
        target_lang: TargetLang | None = None,
        include_inflections: bool = True,
        include_examples: bool = True,
        change_to_raw: bool = False,
        include_paradigm: bool = False,
        include_urls: bool = False,
        limit: int | None = None,
        source_slug: str | None = None,
    ) -> dict[str, Any]:
        """
        Look up 1 to 15 words, inflected forms or Estonian/English/Latvian glosses
        in the South Estonian dictionaries. What several dictionaries say about one
        headword is joined into a single entry: `sources` names them, and a
        definition lists its own `sources` when they differ.
        `matched_via` tells how an entry was found: `lemma` means the word is an
        inflected form of it (`lätsiq` -> `minemä`), `spelling` another spelling of it.
        `_base_forms` lists the dictionary form when that variety has no entry for it.
        `limit` is per word: 10 for one word (max 50), 3 when batching (max 10).
        For short answers set `include_inflections=False` and
        `include_examples=False`. `lang` filters entries, `target_lang` filters
        definitions, `source_slug` searches one dictionary, `include_paradigm`
        adds the model forms of the recorded inflection type, `include_urls` adds
        source links. `change_to_raw=True` returns each dictionary's entry
        separately as it was written in the source, instead of the parsed entry.
        """
        return tools.lookup_words(
            words,
            lang=lang,
            target_lang=target_lang,
            include_inflections=include_inflections,
            include_examples=include_examples,
            change_to_raw=change_to_raw,
            include_paradigm=include_paradigm,
            include_urls=include_urls,
            limit=limit,
            source_slug=source_slug,
        )

    @_tool(capped=True)
    def search_dictionary_semantic(
        query: str,
        lang: SouthEstonianLang | None = None,
        target_lang: TargetLang | None = None,
        limit: int = 10,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        """
        Hybrid semantic (offline Voyage-4-Nano + libSQL DiskANN) and FTS5
        search across South Estonian dictionary definitions. Best for concept
        or meaning queries in Estonian, English, or South Estonian.
        """
        return tools.search_dictionary_semantic(
            query,
            lang=lang,
            target_lang=target_lang,
            limit=limit,
            include_urls=include_urls,
        )

    @_tool(capped=True)
    def find_cognates(
        word: str,
        lang: SouthEstonianLang | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """
        Compare a word across Võro, Seto, Mulgi, Tartu, Leivu, Lutsi and Kraasna.
        For every meaning, `cognates` are words of other varieties with a similar
        stem, `same_meaning` are their other words for it, and `synonyms` are words
        of the variety of `word` itself. `basis` tells whether the match comes
        from a shared dictionary gloss or from the experimental WordNet. Stem
        similarity is a heuristic, not an etymology. `word` can also be an
        Estonian or English meaning.
        """
        return tools.find_cognates(word, lang=lang, limit=limit)

    wordnet = tools.wordnet
    if wordnet.available():

        @_tool(capped=True)
        def lookup_south_estonian_wordnet(
            word: str,
            lang: SouthEstonianLang,
            pos: str | None = None,
            limit: int = 10,
        ) -> dict[str, Any]:
            """Look up a lemma in the South Estonian WordNet (LE-WordNet).

            Returns separate senses with same-variety synonyms, cross-variety
            equivalents, part of speech, EstWN/ILI synset IDs, and Estonian
            (EstWN 2.7) and English (OEWN 2024) definitions. Use a dictionary
            lemma for inflected forms. Limit up to 50 senses.

            Senses shared by more varieties come first. The data is experimental:
            check important forms with `lookup_words` or `search_corpus`.
            """
            return wordnet.lookup(word, lang, pos, limit)

        @_tool(capped=True)
        def get_south_estonian_wordnet_relations(
            synset_id: str,
            lang: SouthEstonianLang,
            relation: WordNetRelation | None = None,
            limit: int = 10,
        ) -> dict[str, Any]:
            """Find direct antonyms, hypernyms (broader), or hyponyms (narrower).

            Pass a synset_id from lookup_south_estonian_wordnet and the same
            variety. Defaults to all three relation types. Limit up to 50 targets.

            The data is experimental: check important forms with `lookup_words`.
            """
            return wordnet.relations(synset_id, lang, relation, limit)

    @_tool(capped=True)
    def find_word_combinations(
        word: str,
        lang: SouthEstonianLang = "vro",
        limit: int = 10,
    ) -> dict[str, Any]:
        """
        Find the words most often used together with one word, to choose a natural
        phrase instead of translating word by word (`nõvvo` -> `andma`, `küsümä`).
        All forms of the word are counted. Each result has the base form of the
        other word, `count`, the usual `phrases` as written, and an `example`.
        Counts come from the corpus texts `search_corpus` covers, within 3 words in
        one clause; `sampled` means only part of the texts with a common word were
        read. Few or no results mean little text, not that a phrase is wrong.
        """
        return tools.find_word_combinations(word, lang=lang, limit=limit)

    @_tool(capped=True)
    def get_word_usage_examples(
        words: str | list[str],
        lang: SouthEstonianLang | None = None,
        limit: int = 5,
        max_snippet_chars: int | None = None,
        expand_inflections: bool = False,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        """
        Look up attested corpus word frequencies and usage examples for one or
        up to 15 words across any South Estonian language (omit `lang` for all 7).
        Set `expand_inflections=True` to also search recorded dictionary
        inflections of a headword. Examples identify the `matched_form`;
        frequencies describe the input form.
        Set `max_snippet_chars` (80..1000) to keep snippets compact when batching.
        Attaches LID warnings only when classifier disagreement is >= 70%.
        """
        return tools.get_word_usage_examples(
            words,
            lang=lang,
            limit=limit,
            max_snippet_chars=max_snippet_chars,
            expand_inflections=expand_inflections,
            include_urls=include_urls,
        )

    @_tool(capped=True)
    def search_corpus(
        query: str,
        lang: SouthEstonianLang | None = None,
        mode: SearchMode = "hybrid",
        source_slug: str | None = None,
        unit_level: str | None = None,
        include_context: bool = False,
        limit: int = 10,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        """
        Search monolingual South Estonian corpus units across all 7 languages.
        `mode`: 'fts' (BM25), 'vector' (offline Voyage-4-Nano + DiskANN), or
        'hybrid' (RRF fusion, default). Set `include_context=True` to fetch
        adjacent +-1 units from the same document; LID warnings appear only on
        strong disagreement (>= 70%).
        """
        return tools.search_corpus(
            query,
            lang=lang,
            mode=mode,
            source_slug=source_slug,
            unit_level=unit_level,
            include_context=include_context,
            limit=limit,
            include_urls=include_urls,
        )

    @_tool(capped=True)
    def search_parallel_examples(
        query: str,
        lang: SouthEstonianLang | None = None,
        target_lang: Literal["et", "en", "de", "lv"] | None = None,
        mode: SearchMode = "hybrid",
        origin_filter: str | None = None,
        include_context: bool = False,
        include_low_quality: bool = False,
        limit: int = 10,
        include_urls: bool = False,
    ) -> dict[str, Any]:
        """
        Search aligned examples and contextual dictionary pairs across source and
        target text. Common target languages include Estonian, English, German
        and Latvian. `origin_filter`
        accepts 'human', 'llm', 'mt' (or comma-separated). Omits raw quality
        scores when clean and surfaces warnings only when thresholds are crossed.
        By default skips untranslated copies, weak vector-only matches, and
        MT/LLM pairs the quality rater flagged as poor; set
        `include_low_quality=True` to keep them.
        """
        return tools.search_parallel_examples(
            query,
            lang=lang,
            target_lang=target_lang,
            mode=mode,
            origin_filter=origin_filter,
            include_context=include_context,
            include_low_quality=include_low_quality,
            limit=limit,
            include_urls=include_urls,
        )

    @_tool()
    def word_exists_in_bag(
        words: str | list[str],
        lang: SouthEstonianLang | None = None,
        include_languages: bool = False,
    ) -> dict[str, Any]:
        """
        Fast, low-context check of whether up to 100 word surface forms exist
        in `word_frequencies`. Returns `{word: count}` by default (0 = absent),
        or `{word: {"total_count": int, "languages": [...]}}` when
        `include_languages=True`. Existence does not prove standardness.
        """
        return tools.word_exists_in_bag(words, lang=lang, include_languages=include_languages)

    @_tool()
    def count_text(text: str) -> dict[str, int]:
        """
        Count output length for drafting constraints. Returns
        `{"characters": int, "words": int, "estimated_sentences": int}`.
        """
        return tools.count_text(text)

    @_tool(capped=True)
    def lint_text(
        text: str,
        lang: SouthEstonianLang = "vro",
        checks: list[LintCheck] | None = None,
        detail: bool = False,
        limit: int = 25,
    ) -> dict[str, Any]:
        """
        Unified draft-checking tool designed for low-context text review. Runs
        multiple checks in one call: `purity` (see `check_purity`),
        `unknown` (absent from word bag), and GiellaLT checks where available
        (`spell`, `grammar`, `analyzer` for `vro`, `mulgi`, and `seto`).
        Defaults to `["purity", "unknown", "spell", "grammar"]` for those three
        varieties and `["purity", "unknown"]` for other varieties. Unsupported
        checks are skipped with an explanation. With `detail=False` (default), returns compact deduplicated
        word lists for large texts; set `detail=True` to include rule hints and
        full spell/grammar suggestions. Use surgical tools (`analyze_word`,
        `suggest_correction`, `lookup_words`) to inspect flagged items.
        """
        return tools.lint_text(
            text,
            lang=lang,
            checks=list(checks) if checks is not None else None,
            detail=detail,
            limit=limit,
        )

    @_tool()
    def find_unknown_words(
        text: str,
        lang: SouthEstonianLang | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """
        Low-context scan of a South Estonian text returning unique word forms
        absent from `word_frequencies` (optionally restricted to `lang`), plus
        checked token count.
        """
        return tools.find_unknown_words(text, lang=lang, limit=limit)

    @_tool()
    def find_unrecognized_words(
        text: str,
        lang: GiellaLang = "vro",
        prefilter: bool = False,
        limit: int = 50,
        prefilter_lang: SouthEstonianLang | None = None,
    ) -> dict[str, Any]:
        """
        Low-context scan of Võro, Mulgi, or Seto text returning unique word
        forms that the GiellaLT analyzer for `lang` marks as unrecognized (+?).
        Set `prefilter=True` to first skip forms present in `word_frequencies`
        (defaults to `lang`, or override via `prefilter_lang`).
        """
        return tools.find_unrecognized_words(
            text,
            lang=lang,
            prefilter=prefilter,
            limit=limit,
            prefilter_lang=prefilter_lang,
        )

    @_tool()
    def analyze_word(
        words: str | list[str],
        lang: GiellaLang = "vro",
        hyphenate: bool = False,
    ) -> dict[str, Any]:
        """
        Surgical morphological analysis via GiellaLT (`vro`, `mulgi`, or `seto`)
        for one or up to 100 words in one pass. Returns `{word: [analysis_strings]}`
        (empty list = unrecognized; `+X` = the form occurs in texts, but its
        grammar is not known). `hyphenate=True` adds `_hyphenation` with the
        syllable breaks (`raa-ma-du-ko-go`). Treat output as guidance.
        """
        return tools.analyze_word(words, lang=lang, hyphenate=hyphenate)

    @_tool()
    def suggest_correction(
        form: str, lang: GiellaLang = "vro",
    ) -> dict[str, Any]:
        """
        Surgical correction helper for one bad/unknown form (`vro`, `mulgi`, or
        `seto`). Combines the GiellaLT speller (when available for `lang`),
        dictionary entries, and analyzer verification to return
        `{"form": ..., "lang": ..., "valid": bool, "alternatives": [...]}` (up
        to 3 ranked alternatives), plus `seen_in_word_bag` for invalid forms.
        """
        return tools.suggest_correction(form, lang=lang)

    @_tool()
    def generate_forms(
        lemma: str,
        tags: str | None = None,
        lang: GiellaLang = "vro",
    ) -> dict[str, Any]:
        """
        Generate inflected form(s) for one exact GiellaLT analysis (`vro`,
        `mulgi`, or `seto`), e.g. `lemma="uma"`, `tags="A+Sg+Ill"` or
        `tags="N+Sg+Ine"` (include POS prefix). Use `generate_paradigm` for a
        full declension/conjugation table without specifying GiellaLT tags.
        """
        return tools.generate_forms(lemma, tags=tags, lang=lang)

    @_tool()
    def convert_estonian_forms(
        words: str | list[str],
        lang: GiellaLang = "vro",
        limit: int = 3,
    ) -> dict[str, Any]:
        """
        Convert Standard Estonian word forms (up to 50) into the matching
        South Estonian form in `vro`, `seto`, or `mulgi`, e.g. `kirikusse` ->
        `kerikuhe`, `lähen` -> `lää`. Vabamorf analyses the Estonian form, the
        dictionary maps the lemma by exact Estonian gloss, GiellaLT generates
        the same case/person, and corpus `freq` ranks results (up to `limit`).
        Ambiguous forms return every reading. When nothing can be generated
        (adverbs, pronouns, missing lemma) a `note` and candidate `lemmas` are
        returned for `generate_paradigm` or `lookup_words`.
        """
        return tools.convert_estonian_forms(words, lang=lang, limit=limit)

    @_tool()
    def generate_paradigm(
        lemma: str,
        pos: Literal["N", "A", "V"] | None = None,
        lang: GiellaLang = "vro",
    ) -> dict[str, Any]:
        """
        Generate a full declension or conjugation table for a word in Võro
        (`vro`), Mulgi (`mulgi`), or Seto (`seto`) in a single GiellaLT pass
        without needing to know GiellaLT tag syntax. If `pos` (`N`, `A`, or `V`)
        is omitted, it is auto-detected via the analyzer. Returns singular/plural
        cases for nouns/adjectives or present/past/conditional/imperative/non-finite
        forms for verbs.
        """
        return tools.generate_paradigm(lemma, pos=pos, lang=lang)

    @_tool()
    def spellcheck(
        text: str,
        lang: GiellaLang = "vro",
        limit: int | None = None,
    ) -> dict[str, Any]:
        """
        Token-level spellcheck via GiellaLT/Divvun (`vro`, `mulgi`, or `seto`).
        Returns deduplicated unknown words with up to 3 ranked suggestions each
        (default limit 10, max 50). Treat results as warnings, not final proof.
        """
        return tools.spellcheck(text, lang=lang, limit=limit)

    @_tool()
    def grammar_check(
        text: str,
        lang: GiellaLang = "vro",
        limit: int | None = None,
    ) -> dict[str, Any]:
        """
        Sentence-level grammar warnings for `vro`, `mulgi`, and `seto`.
        Uses native GiellaLT Divvun grammar checkers (`.zcheck`) with 27 rules
        (26 for `mulgi`) covering agreement, negation, infinitives, cases,
        commas, spacing and spelling when `divvun-checker` is installed, with a
        pure-FST fallback otherwise. Most rules are experimental and miss many
        errors, so an empty list does not mean the text is correct.
        Returns `word`, `span`, `code`, `message` and up to 3 suggestions per
        finding (default limit 10, max 50). `rules` gives the reason for each
        rule that marked something and whether it is experimental.
        """
        return tools.grammar_check(text, lang=lang, limit=limit)

    @_tool()
    def classify_language(
        text: str,
        context_before: str | None = None,
        context_after: str | None = None,
        source_lang_prior: str | None = None,
        mode: ClassifierMode = "auto",
        document_mode: bool = False,
        top_k: int = 4,
    ) -> dict[str, Any]:
        """
        Identify the language of a text: Estonian or a South Estonian variety, and
        common other languages. The bundled model gives percentages; treat
        anything under 0.8 as uncertain, above all for short texts and between
        Võro, Seto and Tartu. `context_before`/`context_after` help with short
        text. `source_lang_prior`, `mode` and `document_mode` only matter when the
        larger optional classifier is installed.
        """
        return tools.classify_language(
            text,
            context_before=context_before,
            context_after=context_after,
            source_lang_prior=source_lang_prior,
            mode=mode,
            document_mode=document_mode,
            top_k=top_k,
        )

    @_tool(capped=True)
    def check_purity(
        text: str,
        lang: SouthEstonianLang = "vro",
        detail: bool = False,
        limit: int = 100,
    ) -> dict[str, Any]:
        """
        Find Standard Estonian words in a text meant to be in `lang`, and report
        the most likely `language` of the whole text. A word is `flagged` when the
        variety's analyser does not know it and it has Estonian `evidence`:
        `ending` (Estonian inflection rules), `estonian_vocabulary` (used in the
        dataset's Estonian texts, rare in the variety) or `language_id` (model).
        Recent loans can be flagged by mistake and Estonian words that also exist
        in the variety are not found. `detail=True` adds hints for the endings.
        """
        return tools.check_purity(text, lang=lang, detail=detail, limit=limit)

    @_tool(network=True)
    def translate_mt(
        text: str,
        source_lang: str = "vro",
        target_lang: str = "et",
        backend: MTBackend = "auto",
    ) -> dict[str, Any]:
        """
        Machine translation for Võro and Seto. Supports bidirectional
        `vro` <-> `et`/`en`/`fi`/`ru`/`hu`/`lv`/`no` and `seto` -> those
        targets (via `vro` transfer; translating INTO `seto` is disallowed).
        `backend="auto"` uses TartuNLP/Neurotõlge API for `vro` with automatic
        fallback to offline Smugri NMT (`mt_smugri_fp16`), or offline directly
        for `seto` source.
        """
        return tools.translate_mt(
            text,
            source_lang=source_lang,
            target_lang=target_lang,
            backend=backend,
        )

    @_tool()
    def get_grammar_resource(
        lang: SouthEstonianLang = "vro",
        topic: GrammarTopic = "overview",
    ) -> dict[str, Any]:
        """
        Retrieve standardized Markdown grammar, inflection, and translator
        reference guides for any South Estonian language. Use `topic="guide"`
        for the translator/post-editor guide.
        """
        return tools.get_grammar_resource(lang=lang, topic=topic)

    @_tool()
    def get_language_stats(lang: SouthEstonianLang | None = None) -> dict[str, Any]:
        """
        Report corpus unit, translation, dictionary entry, inflection, word
        frequency, and vector counts in `south_estonian.db` (overall or per
        language).
        """
        return tools.get_language_stats(lang=lang)

    @_tool()
    def check_setup() -> dict[str, Any]:
        """
        Report compact database, Giella, offline ML model, resource, and rules
        availability. Healthy components return `true`; unavailable components
        include diagnostic details and setup hints.
        """
        return tools.check_setup()

    return mcp


USAGE = """usage: south-estonian-mcp [setup | check | serve]

  (no command)   run the MCP server on stdin/stdout
  setup          download the dataset and language tools (setup --help for options)
  check          show which parts are installed
  serve          run the MCP server over HTTP (HOST, PORT, MCP_PATH and MCP_ALLOWED_HOSTS variables)
"""


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "setup":
        from .installer import main as setup

        setup(sys.argv[2:])
    elif command == "check":
        from .check_setup import main as check

        check()
    elif command == "serve":
        import uvicorn

        uvicorn.run(
            create_server(_allowed_hosts_from_env()).streamable_http_app(),
            host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")),
        )
    elif command:
        print(USAGE, end="")
        raise SystemExit(0 if command in {"-h", "--help"} else 2)
    else:
        create_server().run()


if __name__ == "__main__":
    main()
