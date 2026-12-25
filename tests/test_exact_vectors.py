from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import libsql
import numpy as np

from vro_mcp import exact_vectors
from vro_mcp.db import SouthEstonianStore

DIM = 16
LANGS = ["vro", "seto", "mulgi"]


def _database(path: Path, seed: int = 0) -> np.ndarray:
    """300 units with one or two translations each; returns a query vector."""
    rng = np.random.default_rng(seed)
    conn = libsql.connect(str(path))
    conn.executescript(
        f"""
        CREATE TABLE corpus_units (id INTEGER PRIMARY KEY, unit_id TEXT, lang TEXT, unit_level TEXT, doc_id TEXT,
            unit_idx INTEGER, source_slug TEXT, text TEXT, lid_lang TEXT, lid_conf INTEGER, orig_vec F8_BLOB({DIM}));
        CREATE TABLE corpus_translations (id INTEGER PRIMARY KEY, unit_rowid INTEGER, lang TEXT, target_lang TEXT,
            translated_text TEXT, origin TEXT, engine TEXT, reliability INTEGER, q_overall INTEGER, q_meaning INTEGER,
            q_omission INTEGER, q_addition INTEGER, q_facts INTEGER, q_naturalness INTEGER, q_repetition INTEGER,
            q_artifacts INTEGER, q_intrusion INTEGER, q_integrity INTEGER, q_uncertain INTEGER, tr_vec F8_BLOB({DIM}));
        CREATE TABLE dict_entries (id INTEGER PRIMARY KEY, entry_id TEXT, lang TEXT, headword TEXT, pos TEXT,
            source_slug TEXT);
        CREATE TABLE dict_definitions (id INTEGER PRIMARY KEY, entry_rowid INTEGER, lang TEXT, target_lang TEXT,
            definition_text TEXT, norm_def TEXT, sense TEXT, def_vec F8_BLOB({DIM}));
        CREATE VIRTUAL TABLE dict_fts USING fts5(headword, definition_text, lang UNINDEXED, entry_rowid UNINDEXED);
        CREATE VIRTUAL TABLE corpus_fts USING fts5(text);
        CREATE VIRTUAL TABLE corpus_translations_fts USING fts5(translated_text);
        """
    )
    query = rng.normal(size=DIM)

    def vec() -> str:
        return json.dumps((query + rng.normal(size=DIM) * rng.uniform(0.2, 3)).tolist())

    tid = 0
    for i in range(1, 301):
        # Gaps in the ids, one missing vector, and a language far smaller than the others.
        uid, lang = i * 3, "mulgi" if i % 50 == 0 else LANGS[i % 2]
        conn.execute(
            "INSERT INTO corpus_units VALUES (?,?,?,?,'d',?,?,?,?,900,vector8(?))",
            (uid, f"u{uid}", lang, "sentence" if i % 3 else "paragraph", i, f"s{i % 4}", f"text {i}", lang, vec()),
        )
        for target in ("et", "en")[: 1 + i % 2]:
            tid += 1
            conn.execute(
                "INSERT INTO corpus_translations (id,unit_rowid,lang,target_lang,translated_text,origin,reliability,"
                "tr_vec) VALUES (?,?,?,?,?,?,500,vector8(?))",
                (tid * 2, uid, lang, target, f"tõlge {tid}", "human" if i % 7 == 0 else "mt", vec()),
            )
        conn.execute("INSERT INTO dict_entries VALUES (?,?,?,?,'n','synaq')", (i, f"e{i}", lang, f"sõna{i}"))
        conn.execute(
            "INSERT INTO dict_definitions VALUES (?,?,?,?,?,?,NULL,vector8(?))",
            (i, i, lang, "et" if i % 5 else "en", f"tähendus {i}", f"tähendus {i}", vec()),
        )
    conn.execute("UPDATE corpus_units SET orig_vec = NULL WHERE id = 9")
    for index, table, column in (
        ("idx_dict_def_vec", "dict_definitions", "def_vec"),
        ("idx_corpus_orig_vec", "corpus_units", "orig_vec"),
        ("idx_translations_vec", "corpus_translations", "tr_vec"),
    ):
        conn.execute(f"CREATE INDEX {index} ON {table}(libsql_vector_idx({column}, 'metric=cosine'))")
    conn.commit()
    conn.close()
    return query.astype(np.float32)


class ExactVectorTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "se.db"
        self.query = _database(self.path)
        self.store = SouthEstonianStore(self.path)
        self.addCleanup(self.store.close)
        self.conn = libsql.connect(str(self.path))
        self.addCleanup(self.conn.close)

    def _expected(self, table: str, column: str, where: str, count: int) -> list[tuple[int, float]]:
        # vector32 keeps the query unrounded, as exact search does.
        return self.conn.execute(
            f"SELECT id, vector_distance_cos(vector32(vector_extract({column})), vector32(?)) d FROM {table} "
            f"WHERE {column} IS NOT NULL AND {where} ORDER BY d, id LIMIT ?",
            (json.dumps(self.query.tolist()), count),
        ).fetchall()

    def _candidates(self, table: str, **filters):
        found = self.store._exact_candidates(self.conn, table, json.dumps(self.query.tolist()), 25, **filters)
        return json.loads(found)

    def test_candidates_equal_the_databases_own_full_scan(self) -> None:
        linked = "id IN (SELECT unit_rowid FROM corpus_translations WHERE target_lang='en' AND origin='human')"
        cases = [
            ("dict_definitions", "def_vec", "1", {"filters": {}}),
            ("dict_definitions", "def_vec", "lang='mulgi' AND target_lang='en'",
             {"filters": {"lang": ["mulgi"], "target_lang": ["en"]}}),
            ("corpus_units", "orig_vec", "1", {"filters": {}}),
            ("corpus_units", "orig_vec", "lang='seto' AND source_slug='s1' AND unit_level='sentence'",
             {"filters": {"lang": ["seto"], "source_slug": ["s1"], "unit_level": ["sentence"]}}),
            ("corpus_translations", "tr_vec", "lang='vro' AND origin IN ('human','mt') AND target_lang='et'",
             {"filters": {"lang": ["vro"], "target_lang": ["et"], "origin": ["human", "mt"]}}),
            ("corpus_units", "orig_vec", linked,
             {"filters": {}, "translation_filters": {"target_lang": ["en"], "origin": ["human"]}}),
            ("corpus_units", "orig_vec", "lang='none'", {"filters": {"lang": ["none"]}}),
        ]
        for table, column, where, filters in cases:
            with self.subTest(table=table, where=where):
                expected, found = self._expected(table, column, where, 25), self._candidates(table, **filters)
                self.assertEqual([r[0] for r in found], [r[0] for r in expected])
                np.testing.assert_allclose([r[1] for r in found], [r[1] for r in expected], atol=1e-5)

    def test_every_search_uses_exact_results_and_respects_filters(self) -> None:
        best = self._expected("dict_definitions", "def_vec", "lang='mulgi'", 3)
        hits = self.store.search_dictionary_semantic(self.query, lang="mulgi", limit=3)
        self.assertEqual([h["headword"] for h in hits], [f"sõna{i}" for i, _ in best])
        best = self._expected("corpus_units", "orig_vec", "1", 5)
        hits = self.store.search_corpus("", query_vec=self.query, mode="vector", limit=5)
        self.assertEqual([h["unit_id"] for h in hits], [f"u{i}" for i, _ in best])
        hits = self.store.search_parallel_examples(
            "", query_vec=self.query, mode="vector", lang="seto", target_lang="et", origin_filter="human", limit=5
        )
        self.assertTrue(hits)
        self.assertEqual({(h["lang"], h["target_lang"], h["origin"]) for h in hits}, {("seto", "et", "human")})

    def test_equal_vectors_are_ordered_by_id(self) -> None:
        self.conn.execute("UPDATE dict_definitions SET def_vec = vector8(?)", (json.dumps(self.query.tolist()),))
        self.conn.commit()
        self.assertEqual([r[0] for r in self._candidates("dict_definitions", filters={})], list(range(1, 26)))

    def test_vector_files_match_the_database_and_stale_ones_are_ignored(self) -> None:
        before = self._candidates("corpus_translations", filters={"lang": ["vro"]})
        exact_vectors.main([str(self.path)])
        self.assertEqual(len(list(self.path.parent.glob("*.vectors.npz"))), 3)
        self.assertEqual(list(self.path.parent.glob("*.partial")), [])
        with patch.object(exact_vectors, "read_table", side_effect=AssertionError("read the database")):
            self.store = SouthEstonianStore(self.path)
            self.assertEqual(self._candidates("corpus_translations", filters={"lang": ["vro"]}), before)
        self.conn.close()
        self.store.close()
        self.path.unlink()
        _database(self.path, seed=1)
        mark = exact_vectors.fingerprint(self.path)
        self.assertIsNone(
            exact_vectors.load_file(exact_vectors.vector_file(self.path, "corpus_units"), "corpus_units", mark)
        )

    def test_falls_back_to_the_index(self) -> None:
        with patch.dict(os.environ, {"VRO_VECTOR_SEARCH": "index"}):
            self.assertIsNone(self.store._exact_candidates(self.conn, "corpus_units", "[1.0]", 5, filters={}))
            self.assertTrue(self.store.search_corpus("", query_vec=self.query, mode="vector", limit=5))
        with patch.object(exact_vectors, "read_table", side_effect=ValueError("unreadable")):
            self.assertTrue(self.store.search_corpus("", query_vec=self.query, mode="vector", limit=5))


if __name__ == "__main__":
    unittest.main()
