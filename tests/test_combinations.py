from __future__ import annotations

import re
import sqlite3
import unittest
from collections import Counter

from vro_mcp.combinations import Background, combinations, key
from vro_mcp.config import load_settings
from vro_mcp.tools import VroTools


def corpus(rows: list[tuple[str, str]]) -> sqlite3.Connection:
    """Only the corpus tables: the tool must work without any other source of counts."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE corpus_units (id INTEGER PRIMARY KEY, lang TEXT, doc_id TEXT, text TEXT)")
    conn.execute("CREATE VIRTUAL TABLE corpus_fts USING fts5(text, content='corpus_units', content_rowid='id', "
                 "tokenize='unicode61 remove_diacritics 0')")
    conn.executemany("INSERT INTO corpus_units (lang, doc_id, text) VALUES ('vro', ?, ?)", rows)
    conn.execute("INSERT INTO corpus_fts (corpus_fts) VALUES ('rebuild')")
    return conn


def run(rows: list[tuple[str, str]], forms: list[str]) -> dict:
    conn = corpus(rows)
    return combinations(conn, Background().get(conn, 0, "vro"), forms, "vro", lambda words: {}, 10)


FILLER = [(f"f{i}", f"Sõna{chr(97 + i % 26)} tõinõ{chr(97 + i // 26)} kolmas mõts maja.") for i in range(300)]


class CountingTests(unittest.TestCase):
    def test_counts_use_only_the_corpus_texts(self) -> None:
        rows = [("a", "Tä and nõvvo mullõ."), ("b", "Mi and nõvvo naabrilõ."), ("c", "Kiä and nõvvo latsilõ?")]
        result = run(rows + FILLER, ["nõvvo"])
        self.assertEqual(result["occurrences"], 3)
        self.assertEqual([(item["word"], item["count"]) for item in result["combinations"]], [("and", 3)])
        self.assertIn(result["combinations"][0]["example"], [text for _, text in rows])

    def test_one_document_and_reprinted_lines_are_not_enough(self) -> None:
        same_document = [("a", f"{w} and nõvvo {w}lõ.") for w in ("Tä", "Mi", "Ti", "Nä")]
        self.assertEqual(run(same_document + FILLER, ["nõvvo"])["combinations"], [])
        reprinted = [(str(i), "Tä and nõvvo mullõ.") for i in range(5)]
        self.assertEqual(run(reprinted + FILLER, ["nõvvo"])["combinations"], [])

    def test_words_across_a_comma_do_not_count(self) -> None:
        rows = [(str(i), f"{w} and, nõvvo {w}lõ.") for i, w in enumerate(("Tä", "Mi", "Ti", "Nä"))]
        self.assertEqual(run(rows + FILLER, ["nõvvo"])["combinations"], [])

    def test_spellings_are_joined(self) -> None:
        self.assertEqual({key(word) for word in ("lätsiq", "lätsi’", "lätsi'", "Lätsi")}, {"lätsi"})
        self.assertEqual(Counter(map(key, ["q", "aq"])), Counter(["q", "aq"]))


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = VroTools(load_settings())
        if not cls.tools.settings.south_estonian_db.exists():
            raise unittest.SkipTest("dataset unavailable")
        if not cls.tools.giella.availability(lang="vro")["analyzer"]["available"]:
            raise unittest.SkipTest("GiellaLT analyser unavailable")

    def test_natural_combinations(self) -> None:
        result = self.tools.find_word_combinations("nõvvo")
        self.assertLessEqual({"andma", "küsümä"}, {item["word"] for item in result["combinations"]})

    def test_examples_are_texts_of_the_dataset(self) -> None:
        result = self.tools.find_word_combinations("vihm", limit=5)
        self.assertTrue(result["combinations"])
        with self.tools._get_south_estonian()._connection() as conn:
            for item in result["combinations"]:
                phrase = " ".join(re.findall(r"[^\W_]+", item["example"][:60])[:-1])
                ids = conn.execute("SELECT rowid FROM corpus_fts WHERE corpus_fts MATCH ?", (f'"{phrase}"',)).fetchall()
                texts = [conn.execute("SELECT text FROM corpus_units WHERE id = ?", row).fetchone()[0] for row in ids]
                self.assertTrue(any(" ".join(text.split()).startswith(item["example"]) for text in texts), phrase)

    def test_bad_input(self) -> None:
        self.assertEqual(self.tools.find_word_combinations(" ")["error"], "missing_parameter")
        self.assertEqual(self.tools.find_word_combinations("kats sõnna")["error"], "invalid_parameter")
        self.assertEqual(self.tools.find_word_combinations("xyzzyq")["combinations"], [])


if __name__ == "__main__":
    unittest.main()
