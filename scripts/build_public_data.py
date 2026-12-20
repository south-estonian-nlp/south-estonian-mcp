#!/usr/bin/env python3
"""Build public South Estonian MCP databases directly and exclusively from vro-corpora Postgres.

Never bypasses vro-corpora: all corpus units, human translations, dictionary entries,
and 512D Matryoshka voyage-4-large embeddings come straight from vro-corpora's active
PostgreSQL releases.

Usage:
    # Step 1 (in vro-corpora venv with psycopg + numpy):
    python scripts/build_public_data.py export --edition open --out /path/to/open.db
    python scripts/build_public_data.py export --edition research --out /path/to/research.db

    # Step 2 (in venv with libsql):
    python scripts/build_public_data.py finalize --db /path/to/open.db
    python scripts/build_public_data.py finalize --db /path/to/research.db
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vro_mcp.public_data import APPLICATION_ID, SOURCES_FILE, verify_public_data
from vro_mcp.tokenization import tokenize

_COMBINING_ACUTE = "\u0301"
_PALATALIZABLE = frozenset("dlnrstDLNRST")
_LOOKUP_STRIP_CHARS = frozenset("´ʼ’‘'`·•|")


def normalize_db_text(value: str) -> str:
    text = unicodedata.normalize("NFD", (value or "").strip())
    out: list[str] = []
    for ch in text:
        if ch == _COMBINING_ACUTE and out and out[-1] in _PALATALIZABLE:
            continue
        if ch in _LOOKUP_STRIP_CHARS:
            continue
        out.append(ch)
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", "".join(out))).strip().lower()

SCHEMA_SQL = (Path(__file__).resolve().parent / "public_data_schema.sql").read_text(encoding="utf-8")
OPEN_LICENSES = frozenset({"CC-BY-4.0", "CC-BY-SA-3.0", "CC-BY-SA-4.0", "Public Domain"})
SOUTH_ESTONIAN_LANGS = ("vro", "seto", "mulgi", "tartu", "leivu", "lutsi", "kraasna")
CHUNK_VERSION = "chars1600-overlap200-v1"
VEC_DIM = 512

VEC_TABLES = (
    ("dict_definitions", "id", "def_vec", "idx_dict_def_vec"),
    ("corpus_translations", "id", "tr_vec", "idx_translations_vec"),
    ("corpus_units", "id", "orig_vec", "idx_corpus_orig_vec"),
)


def _first_chunk(text: str, maximum: int = 1600) -> str:
    text = text.strip()
    if len(text) <= maximum:
        return text
    boundary = text.rfind(" ", maximum // 2, maximum)
    end = boundary if boundary > 0 else maximum
    return text[:end].strip()


def _passage_id(language: str, text: str) -> str:
    piece = _first_chunk(text)
    return hashlib.sha256((CHUNK_VERSION + "\0" + language + "\0" + piece).encode("utf-8")).hexdigest()


def _allowed_sources(edition: str) -> dict[str, dict]:
    all_sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    if edition == "research":
        return all_sources
    if edition == "open":
        return {slug: cfg for slug, cfg in all_sources.items() if cfg.get("license") in OPEN_LICENSES}
    raise ValueError(f"Unknown edition: {edition}")


def _connect_pg(vro_corpora_root: Path):
    sys.path.insert(0, str(vro_corpora_root))
    from scripts.embeddings.store import connect
    return connect()


def _fetch_large_vectors(pg, passage_ids: set[str], np_mod) -> dict[str, str]:
    """Batch primary-key lookup of 2048D voyage-4-large vectors -> 512D L2-normalized JSON."""
    if not passage_ids:
        return {}
    pids = list(passage_ids)
    out: dict[str, str] = {}
    t0 = time.time()
    for start in range(0, len(pids), 5000):
        batch = pids[start : start + 5000]
        rows = pg.execute(
            """
            SELECT passage_id, embedding::text
            FROM embeddings.vectors
            WHERE model = 'large' AND passage_id = ANY(%s)
            """,
            (batch,),
        ).fetchall()
        for pid, vec_txt in rows:
            arr = np_mod.fromstring(vec_txt.strip("[]"), sep=",", dtype=np_mod.float32)[:VEC_DIM]
            norm = float(np_mod.linalg.norm(arr))
            if norm > 1e-12:
                arr = arr / norm
            out[pid] = "[" + ",".join(f"{float(x):.5f}" for x in arr) + "]"
    print(f"  [pg-vecs] fetched {len(out):,} / {len(pids):,} voyage-4-large vectors in {time.time() - t0:.1f}s", flush=True)
    return out


def cmd_export(args: argparse.Namespace) -> None:
    import numpy as np

    t0 = time.time()
    allowed = _allowed_sources(args.edition)
    allowed_corpus = sorted(s for s, c in allowed.items() if c["kind"] == "corpus")
    allowed_dict = sorted(s for s, c in allowed.items() if c["kind"] == "dictionary")
    print(f"=== Exporting edition={args.edition} from vro-corpora Postgres ===", flush=True)
    print(f"  Approved corpus sources ({len(allowed_corpus)}): {allowed_corpus}", flush=True)
    print(f"  Approved dict sources   ({len(allowed_dict)}): {allowed_dict}", flush=True)

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    stage_path = out_path.with_suffix(".vecs.sqlite")
    if stage_path.exists():
        stage_path.unlink()

    con = sqlite3.connect(str(out_path))
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    con.executescript(SCHEMA_SQL)

    pg = _connect_pg(Path(args.vro_corpora))

    # 1. Corpus documents & sentence units
    doc_meta: dict[str, tuple[str, str | None, str | None, str]] = {}
    for lang, doc_id, row_json in pg.execute(
        """
        SELECT lang, doc_id, row_json
        FROM corpus.current_documents
        WHERE lang = ANY(%s)
          AND COALESCE(row_json::jsonb->>'source_slug', split_part(doc_id, ':', 1)) = ANY(%s)
        """,
        (list(SOUTH_ESTONIAN_LANGS), allowed_corpus),
    ).fetchall():
        meta = json.loads(row_json) if isinstance(row_json, str) else (row_json or {})
        slug = meta.get("source_slug") or doc_id.split(":")[0]
        title = meta.get("title")
        author = meta.get("author")
        url = meta.get("url") or meta.get("source_url") or allowed[slug]["url"]
        doc_meta[doc_id] = (slug, title, author, url)

    corpus_rows = pg.execute(
        """
        SELECT unit_id, lang, unit_level, doc_id, idx,
               COALESCE(row_json::jsonb->>'source_slug', split_part(doc_id, ':', 1)) AS source_slug,
               text
        FROM corpus.current_units
        WHERE lang = ANY(%s)
          AND unit_level = 'sentence'
          AND text IS NOT NULL AND btrim(text) <> ''
          AND COALESCE(row_json::jsonb->>'source_slug', split_part(doc_id, ':', 1)) = ANY(%s)
        ORDER BY lang, doc_id, idx, unit_id
        """,
        (list(SOUTH_ESTONIAN_LANGS), allowed_corpus),
    ).fetchall()

    used_docs: set[str] = set()
    unit_id_to_rowid: dict[str, int] = {}
    unit_pids: list[tuple[int, str]] = []
    source_langs: dict[str, set[str]] = defaultdict(set)
    source_unit_counts: Counter[str] = Counter()
    wf_counts: Counter[tuple[str, str]] = Counter()

    with con:
        for rowid, (unit_id, lang, unit_level, doc_id, idx, slug, text) in enumerate(corpus_rows, start=1):
            if slug not in allowed:
                continue
            used_docs.add(doc_id)
            if doc_id not in doc_meta:
                doc_meta[doc_id] = (slug, None, None, allowed[slug]["url"])
            con.execute(
                """
                INSERT INTO corpus_units (id, unit_id, lang, unit_level, doc_id, unit_idx, source_slug, text, lid_lang, lid_conf)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (rowid, unit_id, lang, unit_level, doc_id, idx or 0, slug, text, lang, 100),
            )
            unit_id_to_rowid[unit_id] = rowid
            unit_pids.append((rowid, _passage_id(lang, text)))
            source_langs[slug].add(lang)
            source_unit_counts[slug] += 1
            for tok in tokenize(text):
                wf_counts[(lang, tok.lower())] += 1

        con.executemany(
            "INSERT INTO corpus_documents (doc_id, title, author, source_url) VALUES (?, ?, ?, ?)",
            [(d, doc_meta[d][1], doc_meta[d][2], doc_meta[d][3]) for d in sorted(used_docs)],
        )
    print(f"[corpus] exported {len(unit_id_to_rowid):,} sentence units across {len(used_docs):,} docs ({time.time()-t0:.1f}s)", flush=True)

    # 2. Human parallel translations for exported corpus units
    tr_rows = pg.execute(
        """
        SELECT unit_id, lang, target_lang, text, engine
        FROM translations.active_translations
        WHERE origin = 'human'
          AND lang = ANY(%s)
          AND text IS NOT NULL AND btrim(text) <> ''
        """,
        (list(SOUTH_ESTONIAN_LANGS),),
    ).fetchall()

    tr_pids: list[tuple[int, str]] = []
    source_tr_counts: Counter[str] = Counter()
    tr_id = 0
    with con:
        for unit_id, lang, target_lang, tr_text, engine in tr_rows:
            u_rowid = unit_id_to_rowid.get(unit_id)
            if u_rowid is None:
                continue
            tr_id += 1
            con.execute(
                """
                INSERT INTO corpus_translations (id, unit_rowid, lang, target_lang, translated_text, origin, engine, reliability)
                VALUES (?, ?, ?, ?, ?, 'human', ?, 100)
                """,
                (tr_id, u_rowid, lang, target_lang, tr_text, engine or "human"),
            )
            tr_pids.append((tr_id, _passage_id(target_lang, tr_text)))
            slug = doc_meta.get(unit_id.split(":s:")[0], (unit_id.split(":")[0],))[0]
            source_tr_counts[slug] += 1
    print(f"[translations] exported {tr_id:,} human parallel pairs ({time.time()-t0:.1f}s)", flush=True)

    # 3. Unified dictionary (entries, definitions, examples, inflections, inflection_types)
    dict_entries = pg.execute(
        """
        SELECT entry_id, lang, headword, lookup_key, homonym, pos, inflection_type,
               variants, localities, cross_references, notes, source_slug, source_url, raw_entry
        FROM unified_dictionary.entries
        WHERE source_slug = ANY(%s)
        ORDER BY lang, lookup_key, entry_id
        """,
        (allowed_dict,),
    ).fetchall()

    entry_id_to_rowid: dict[str, int] = {}
    entry_headword: dict[int, tuple[str, str, str | None]] = {}
    source_dict_counts: Counter[str] = Counter()

    def _as_text(val) -> str | None:
        if val is None:
            return None
        if isinstance(val, str):
            return val
        return json.dumps(val, ensure_ascii=False)

    with con:
        for rowid, row in enumerate(dict_entries, start=1):
            (entry_id, lang, headword, lookup_key, homonym, pos, infl_type,
             variants, localities, cross_refs, notes, slug, src_url, raw_entry) = row
            con.execute(
                """
                INSERT INTO dict_entries
                (id, entry_id, lang, headword, lookup_key, homonym, pos, inflection_type,
                 variants, localities, cross_references, notes, source_slug, source_url, raw_entry)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (rowid, entry_id, lang, headword, lookup_key or normalize_db_text(headword),
                 homonym, pos, infl_type, _as_text(variants), _as_text(localities),
                 _as_text(cross_refs), _as_text(notes), slug, src_url or allowed[slug]["url"], _as_text(raw_entry)),
            )
            entry_id_to_rowid[entry_id] = rowid
            entry_headword[rowid] = (lang, headword, pos)
            source_langs[slug].add(lang)
            source_dict_counts[slug] += 1

        # Definitions
        def_rows = pg.execute(
            """
            SELECT d.entry_id, d.lang, d.target_lang, d.definition_text, d.sense,
                   d.meaning_passage_id, d.source_evidence
            FROM unified_dictionary.definitions d
            JOIN unified_dictionary.entries e ON e.entry_id = d.entry_id
            WHERE e.source_slug = ANY(%s)
              AND d.definition_text IS NOT NULL AND btrim(d.definition_text) <> ''
            """,
            (allowed_dict,),
        ).fetchall()

        def_pids: list[tuple[int, str]] = []
        concept_buckets: dict[tuple[str, str], list[tuple[str, int, str, str | None, str]]] = defaultdict(list)
        fts_defs_by_entry: dict[int, list[str]] = defaultdict(list)

        for def_id, (entry_id, lang, target_lang, def_text, sense, m_pid, src_ev) in enumerate(def_rows, start=1):
            e_rowid = entry_id_to_rowid.get(entry_id)
            if e_rowid is None:
                continue
            norm_d = normalize_db_text(def_text)
            con.execute(
                """
                INSERT INTO dict_definitions
                (id, entry_rowid, lang, target_lang, definition_text, norm_def, sense, source_evidence)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (def_id, e_rowid, lang, target_lang, def_text, norm_d, sense, _as_text(src_ev)),
            )
            pid = m_pid or _passage_id(target_lang, def_text)
            def_pids.append((def_id, pid))
            fts_defs_by_entry[e_rowid].append(def_text)
            if norm_d and target_lang in ("et", "en"):
                e_lang, e_hw, e_pos = entry_headword[e_rowid]
                concept_buckets[(norm_d, target_lang)].append((e_lang, e_rowid, e_hw, e_pos, def_text))

        # Examples
        ex_rows = pg.execute(
            """
            SELECT ex.entry_id, ex.lang, ex.source_text, ex.target_text, ex.target_lang, ex.locality
            FROM unified_dictionary.examples ex
            JOIN unified_dictionary.entries e ON e.entry_id = ex.entry_id
            WHERE e.source_slug = ANY(%s) AND ex.source_text IS NOT NULL
            """,
            (allowed_dict,),
        ).fetchall()
        con.executemany(
            "INSERT INTO dict_examples (entry_rowid, lang, source_text, target_text, target_lang, locality) VALUES (?, ?, ?, ?, ?, ?)",
            [(entry_id_to_rowid[eid], lang, st, tt, tl, loc) for eid, lang, st, tt, tl, loc in ex_rows if eid in entry_id_to_rowid],
        )

        # Inflections
        infl_rows = pg.execute(
            """
            SELECT i.entry_id, i.lang, i.form, i.lookup_key, i.grammatical_tag, i.raw_text
            FROM unified_dictionary.inflections i
            JOIN unified_dictionary.entries e ON e.entry_id = i.entry_id
            WHERE e.source_slug = ANY(%s) AND i.form IS NOT NULL
            """,
            (allowed_dict,),
        ).fetchall()
        con.executemany(
            "INSERT INTO dict_inflections (entry_rowid, lang, form, lookup_key, grammatical_tag, raw_text) VALUES (?, ?, ?, ?, ?, ?)",
            [(entry_id_to_rowid[eid], lang, form, lk or normalize_db_text(form), tag, raw)
             for eid, lang, form, lk, tag, raw in infl_rows if eid in entry_id_to_rowid],
        )

        # Cognates (shared concept across >= 2 varieties)
        cog_rows = []
        for (ckey, clang), items in concept_buckets.items():
            if len({it[0] for it in items}) >= 2:
                for e_lang, e_rowid, e_hw, e_pos, dtxt in items:
                    cog_rows.append((ckey, clang, e_lang, e_rowid, e_hw, e_pos, dtxt))
        con.executemany(
            "INSERT INTO dict_cognates (concept_key, concept_lang, lang, entry_rowid, headword, pos, definition_text) VALUES (?, ?, ?, ?, ?, ?, ?)",
            cog_rows,
        )

        # dict_fts
        con.executemany(
            "INSERT INTO dict_fts (headword, definition_text, lang, entry_rowid) VALUES (?, ?, ?, ?)",
            [(hw, " ; ".join(fts_defs_by_entry.get(rid, ())), lang, rid)
             for rid, (lang, hw, _) in entry_headword.items()],
        )

        # word_frequencies
        wf_rows = [
            (lang, key, w, cnt)
            for (lang, w), cnt in sorted(wf_counts.items())
            if (key := normalize_db_text(w))
        ]
        con.executemany(
            "INSERT INTO word_frequencies (lang, lookup_key, form, freq) VALUES (?, ?, ?, ?)",
            wf_rows,
        )

        # sources table
        for slug, cfg in allowed.items():
            uc = source_unit_counts.get(slug, 0)
            tc = source_tr_counts.get(slug, 0)
            dc = source_dict_counts.get(slug, 0)
            if uc == 0 and tc == 0 and dc == 0:
                continue
            con.execute(
                """
                INSERT INTO sources (source_slug, langs, unit_count, translation_count, dict_entry_count, sample_title, sample_url, license)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (slug, json.dumps(sorted(source_langs[slug])), uc, tc, dc, cfg["title"], cfg["url"], cfg["license"]),
            )

        # Rebuild FTS5 external-content indexes
        con.execute("INSERT INTO corpus_fts(corpus_fts) VALUES ('rebuild')")
        con.execute("INSERT INTO corpus_translations_fts(corpus_translations_fts) VALUES ('rebuild')")
        con.execute(f"PRAGMA application_id = {APPLICATION_ID}")

    con.close()
    print(f"[dict] exported {len(entry_id_to_rowid):,} entries, {len(def_pids):,} defs, {len(cog_rows):,} cognates ({time.time()-t0:.1f}s)", flush=True)

    # 4. Fetch 100% pure voyage-4-large vectors from Postgres by passage_id PK
    all_pids = {pid for _, pid in unit_pids} | {pid for _, pid in tr_pids} | {pid for _, pid in def_pids}
    vec_map = _fetch_large_vectors(pg, all_pids, np)
    pg.close()

    scon = sqlite3.connect(str(stage_path))
    scon.execute("PRAGMA journal_mode=OFF")
    scon.execute("PRAGMA synchronous=OFF")
    scon.execute("CREATE TABLE vecs (tbl TEXT NOT NULL, row_id INTEGER NOT NULL, vec_json TEXT NOT NULL)")
    for tbl, pairs in (("corpus_units", unit_pids), ("corpus_translations", tr_pids), ("dict_definitions", def_pids)):
        matched = [(tbl, rid, vec_map[pid]) for rid, pid in pairs if pid in vec_map]
        scon.executemany("INSERT INTO vecs VALUES (?, ?, ?)", matched)
        pct = (len(matched) / len(pairs) * 100) if pairs else 100.0
        print(f"  [vecs] {tbl:20s}: {len(matched):7,} / {len(pairs):7,} ({pct:.2f}%) matched voyage-4-large", flush=True)
    scon.execute("CREATE INDEX idx_v ON vecs(tbl)")
    scon.commit()
    scon.close()

    verify_public_data(out_path)
    print(f"Export verified OK: {out_path} ({out_path.stat().st_size / 1e6:.1f} MB) + {stage_path.name}", flush=True)


def cmd_finalize(args: argparse.Namespace) -> None:
    import libsql

    db_path = Path(args.db).resolve()
    stage_path = db_path.with_suffix(".vecs.sqlite")
    assert stage_path.exists(), f"Missing staged vectors: {stage_path}"

    t0 = time.time()
    scon = sqlite3.connect(str(stage_path))
    lcon = libsql.connect(str(db_path))

    for tbl, pk, vec_col, idx in VEC_TABLES:
        cur = scon.execute("SELECT row_id, vec_json FROM vecs WHERE tbl = ?", (tbl,))
        applied = 0
        while True:
            batch = cur.fetchmany(5000)
            if not batch:
                break
            lcon.executemany(f"UPDATE {tbl} SET {vec_col} = vector8(?) WHERE {pk} = ?", [(v, rid) for rid, v in batch])
            lcon.commit()
            applied += len(batch)
        print(f"[finalize] {db_path.name} {tbl:20s}: applied {applied:,} vectors ({time.time()-t0:.1f}s)", flush=True)

    for tbl, _, vec_col, idx in VEC_TABLES:
        lcon.execute(f"DROP INDEX IF EXISTS {idx}")
        lcon.execute(
            f"CREATE INDEX {idx} ON {tbl} "
            f"(libsql_vector_idx({vec_col}, 'metric=cosine', 'compress_neighbors=float1bit', 'max_neighbors=20'))"
        )
        print(f"[finalize] {db_path.name}: built {idx} ({time.time()-t0:.1f}s)", flush=True)

    lcon.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    lcon.commit()
    lcon.execute("VACUUM")
    lcon.close()
    scon.close()
    stage_path.unlink(missing_ok=True)
    verify_public_data(db_path)
    print(f"[finalize] {db_path.name} verified OK ({db_path.stat().st_size / 1e6:.1f} MB)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export", help="Export SQLite DB + staged voyage-4-large vectors from vro-corpora Postgres")
    p_exp.add_argument("--edition", choices=("open", "research"), required=True)
    p_exp.add_argument("--out", required=True)
    p_exp.add_argument("--vro-corpora", default=str(ROOT.parent / "vro-corpora"))

    p_fin = sub.add_parser("finalize", help="Apply staged voyage-4-large vectors and build libSQL DiskANN indexes")
    p_fin.add_argument("--db", required=True)

    args = parser.parse_args()
    if args.cmd == "export":
        cmd_export(args)
    else:
        cmd_finalize(args)


if __name__ == "__main__":
    main()
