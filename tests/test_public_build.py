import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_public_data as build  # noqa: E402


class PublicBuildTests(unittest.TestCase):
    def test_source_scope(self):
        licensed = build._allowed_sources("open")
        research = build._allowed_sources("research")
        self.assertIn("smugri4_vro", licensed)
        self.assertNotIn("wi_ee", licensed)
        self.assertIn("wi_ee", research)
        self.assertTrue(licensed.keys() <= research.keys())
        self.assertFalse(any(c.get("website_scrape") for c in licensed.values()))
        with patch.object(build, "SOURCES_FILE") as registry:
            registry.read_text.return_value = json.dumps({
                "book": {"kind": "corpus", "license": "unknown"},
                "archive": {"kind": "corpus", "license": "research-use"},
            })
            self.assertEqual(build._allowed_sources("research"), {})

    def test_absent_prediction(self):
        with sqlite3.connect(":memory:") as con:
            con.executescript(build.SCHEMA_SQL)
            con.execute("""INSERT INTO corpus_units
                (id, unit_id, lang, unit_level, doc_id, unit_idx, source_slug, text)
                VALUES (1,'u','vro','sentence','d',0,'src','tere')""")
            self.assertEqual(con.execute("SELECT lid_lang,lid_conf FROM corpus_units").fetchone(),
                             (None, None))

    def test_unused_columns_are_dropped(self):
        with sqlite3.connect(":memory:") as con:
            con.executescript(build.SCHEMA_SQL)
            con.execute("ALTER TABLE corpus_translations ADD COLUMN q_overall INTEGER")
            con.execute("""INSERT INTO corpus_translations
                (id, unit_rowid, lang, target_lang, translated_text, origin, q_overall)
                VALUES (1,1,'vro','et','tere','human',5)""")
            con.execute("INSERT INTO word_frequencies (id,lang,lookup_key,form,freq,pos) VALUES (1,'vro','a','a',1,'N')")
            dropped = build.drop_unused(con)
            self.assertIn("corpus_translations.q_overall", dropped)
            self.assertIn("word_frequencies.morph", dropped)
            self.assertIn("dict_examples", dropped)
            self.assertNotIn("word_frequencies.pos", dropped)
            columns = [r[1] for r in con.execute("PRAGMA table_info(corpus_translations)")]
            self.assertEqual(columns, ["id", "unit_rowid", "lang", "target_lang", "translated_text", "origin", "tr_vec"])

    def test_finest_units(self):
        with sqlite3.connect(":memory:") as con:
            con.execute("CREATE TABLE eligible(unit_id,lang,unit_level,doc_id,idx,source_slug,text)")
            for i, (doc, level) in enumerate([
                ("a", "paragraph"), ("a", "sentence"), ("a", "sentence"),
                ("b", "document"), ("b", "paragraph"), ("c", "document"),
                ("d", "utterance"), ("d", "paragraph")
            ]):
                con.execute("INSERT INTO eligible VALUES (?,'vro',?,?,?,'s','text')",
                            (i, level, doc, i))
            self.assertEqual([r[0] for r in con.execute(build.FINEST_UNITS_SQL)], [1,2,4,5,6])

    def test_cached_predictions(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "classification.sqlite"
            with sqlite3.connect(cache) as db:
                db.executescript("""
                    CREATE TABLE inputs(input_id,probabilities);
                    CREATE TABLE windows(unit_id,lang,input_id);
                    INSERT INTO inputs VALUES(1,'[0.4,0.6]'),(2,'[0.9124,0.0876]');
                    INSERT INTO windows VALUES('u','seto',2),('u','seto',1),('v','vro',2);
                """)
            self.assertEqual(build._cached_predictions(cache, {"u":"seto","v":"seto"}, ["vro","seto"]),
                             {"u":("vro",912)})

    def test_missing_texts_are_embedded_with_v3(self):
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import Mock
        v3 = Mock()
        v3.encode.side_effect = lambda texts: [[3.0] + [0.0] * 2047 for _ in texts]
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "a.db"
            with sqlite3.connect(db) as con:
                con.execute("CREATE TABLE corpus_translations(id,translated_text)")
                con.executemany("INSERT INTO corpus_translations VALUES(?,?)", [(1, "kala"), (2, "maja")])
            vectors = {"p1": "stored"}
            with patch.dict(sys.modules, {"scripts.embeddings": SimpleNamespace(),
                                          "scripts.embeddings.backends": SimpleNamespace(SouthEstonianV3=lambda: v3)}), \
                    patch.object(sys, "path", list(sys.path)):
                build._embed_missing(vectors, db, (("corpus_translations", [(1, "p1"), (2, "p2")]),), folder)
        v3.encode.assert_called_once_with(["maja"])
        v3.close.assert_called_once()
        self.assertEqual(vectors["p1"], "stored")
        values = json.loads(vectors["p2"])
        self.assertEqual((len(values), values[0]), (build.VEC_DIM, 1.0))
