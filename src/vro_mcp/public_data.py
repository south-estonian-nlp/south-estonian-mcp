"""Validate the dataset selected for a public deployment or release."""
from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

SOURCES_FILE = Path(__file__).with_name("sources-public.json")
APPLICATION_ID = 0x56524F32


def render_notice(path: Path) -> str:
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        included = {row[0] for row in conn.execute("SELECT source_slug FROM sources")}
        reviewed_counts = conn.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='frequency_scope'"
        ).fetchone()
        aggregate_word_bag = conn.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='word_frequency_metadata'"
        ).fetchone()
    noncommercial = any(sources[slug]["license"] == "CC-BY-NC-SA-4.0" for slug in included)
    sections = [
        "South Estonian MCP public dataset",
        (
            "This database collects works under different licenses. "
            "CC BY-NC-SA 4.0 applies to the SMUGRI-4 material and its adaptations. "
            "Use of the complete database must respect the noncommercial terms. "
            "Other sources retain their own terms. See LICENSE and LICENSE-NC-SA."
            if noncommercial else
            "Compilation and adaptations are distributed under CC BY-SA 4.0. "
            "The original source licenses listed below continue to apply. "
            "See LICENSE and https://creativecommons.org/licenses/by-sa/4.0/."
        ),
    ]
    if reviewed_counts:
        sections.append(
            "Frequencies include aggregate counts for forms found in at least two "
            "independently reviewed works. Example links point only to this edition."
        )
    if aggregate_word_bag:
        sections.append(
            "Word frequencies are pooled counts of individual forms found in at least two "
            "documents across the unified South Estonian corpus and the public corpus. "
            "Website input is limited to extracted text from captured HTML pages. Some inputs have "
            "unknown redistribution terms. The word-frequency table contains "
            "aggregate counts and omits document links, examples, and source text."
        )
    if any(sources[slug].get("website_scrape") for slug in included):
        sections.append(
            "The direct website sources contain extracted HTML page text. "
            "Sources marked unknown have no redistribution grant on record. "
            "The licenses stated elsewhere in this notice apply to their named sources. "
            "Original authors and site publishers retain their applicable rights."
        )
    for slug, source in sources.items():
        if slug not in included:
            continue
        terms = (
            f"{source['license']} — {source['license_url']}" if source["license_url"]
            else "Redistribution terms: unknown"
        )
        sections.append(
            f"{source['title']} ({slug})\n{source['credit']}\n"
            f"{source['url']}\n{terms}\n"
            f"Changes: {source['changes']}"
        )
    return "\n\n".join(sections) + "\n"


def verify_public_data(path: Path) -> None:
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("Expected a database built by scripts/build_public_data.py")
        if conn.execute("""
            SELECT 1 FROM word_frequencies w LEFT JOIN corpus_units u ON w.example_unit_id=u.id
            WHERE typeof(w.example_unit_id)='integer' AND (u.id IS NULL OR w.lang<>u.lang)
            LIMIT 1
        """).fetchone():
            raise ValueError("Invalid local word example reference")
        for table, kind in (("corpus_units", "corpus"), ("dict_entries", "dictionary"),
                            ("dict_inflection_types", "dictionary")):
            slugs = {row[0] for row in conn.execute(f"SELECT DISTINCT source_slug FROM {table}")}
            allowed = {slug for slug, policy in sources.items() if policy["kind"] == kind}
            if slugs - allowed:
                raise ValueError(f"Unapproved sources in {table}: {sorted(slugs - allowed)}")
        for slug, license_name in conn.execute("SELECT source_slug, license FROM sources"):
            # Older release archives used EKI's general download label for this edition.
            if (slug, license_name) == ("eki_vms_dictionary", "CC-BY-4.0"):
                continue
            if slug not in sources or sources[slug]["license"] != license_name:
                raise ValueError(f"Unapproved source metadata for {slug}")
        for table in ("dict_definitions", "dict_examples", "dict_inflections", "dict_cognates", "dict_fts"):
            if conn.execute(f"""
                SELECT 1 FROM {table} d LEFT JOIN dict_entries e ON d.entry_rowid = e.id
                WHERE e.id IS NULL LIMIT 1
            """).fetchone():
                raise ValueError(f"Orphan dictionary rows in {table}")
        allowed_corpus = {slug for slug, policy in sources.items() if policy["kind"] == "corpus"}
        pairs = conn.execute("""
            SELECT DISTINCT u.source_slug, t.origin, t.lang, u.lang
            FROM corpus_translations t LEFT JOIN corpus_units u ON t.unit_rowid = u.id
        """)
        if any(slug not in allowed_corpus or origin != "human" or lang != source_lang
               for slug, origin, lang, source_lang in pairs):
            raise ValueError("Unapproved translations in the public dataset")
        if conn.execute("""
            SELECT 1 FROM corpus_units u LEFT JOIN corpus_documents d USING (doc_id)
            WHERE d.doc_id IS NULL
            LIMIT 1
        """).fetchone():
            raise ValueError("Missing corpus attribution")


if __name__ == "__main__":
    path = Path(sys.argv[1])
    verify_public_data(path)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(render_notice(path), encoding="utf-8")
