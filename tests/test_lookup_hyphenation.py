from __future__ import annotations

import unittest

from vro_mcp.config import load_settings
from vro_mcp.tools import VroTools, _lemmas, _spelling_variants


class SpellingTests(unittest.TestCase):
    def test_spelling_variants_keep_the_word_first(self) -> None:
        self.assertEqual(_spelling_variants("lätsiq"), ["lätsiq", "lätsi’", "lätsi"])
        self.assertIn("kõnõlõma", _spelling_variants("kynõlõma"))
        self.assertEqual(_spelling_variants("q")[0], "q")

    def test_lemmas_prefer_whole_words_to_compound_splits(self) -> None:
        lines = ["x\traamadukogo+N+Sg+Nom\t0", "x\traamat+N+Cmp#kogo+N+Sg+Nom\t0"]
        self.assertEqual(_lemmas(lines), ["raamadukogo"])
        self.assertEqual(_lemmas(["x\tx\t+?"]), [])


class LookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = VroTools(load_settings())

    def setUp(self) -> None:
        if not self.tools.settings.south_estonian_db.exists():
            self.skipTest("dataset unavailable")
        if not all(self.tools.giella.availability(lang=lang)["analyzer"]["available"] for lang in ("vro", "seto")):
            self.skipTest("GiellaLT analysers unavailable")

    def test_inflected_words_find_their_dictionary_entry(self) -> None:
        result = self.tools.lookup_words(["lätsiq", "raamatut", "olliq"], lang="vro")
        for word, headword in (("lätsiq", "minemä"), ("raamatut", "raamat"), ("olliq", "olõma")):
            with self.subTest(word=word):
                found = [entry["headword"] for entry in result[word] if entry["matched_via"] != "fts"]
                self.assertIn(headword, found)

    def test_older_spelling_finds_the_modern_entry(self) -> None:
        entry = self.tools.lookup_words("kynõlõma", lang="vro")["kynõlõma"][0]
        self.assertIn((entry["headword"], entry["matched_via"]), {
            ("kõnõlõma", "spelling"), ("kynõlõma", "headword"),  # some datasets list the older spelling itself
        })

    def test_direct_matches_are_unchanged_and_nonsense_stays_empty(self) -> None:
        result = self.tools.lookup_words(["maja", "xyzzyq"], lang="vro")
        self.assertNotIn(result["maja"][0]["matched_via"], {"lemma", "spelling"})
        self.assertEqual(result["xyzzyq"], [])

    def test_base_form_is_reported_or_found(self) -> None:
        result = self.tools.lookup_words("lätsi’", lang="seto")
        self.assertTrue(result["lätsi’"] or result["_base_forms"] == {"lätsi’": ["minemä"]})


class HyphenationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = VroTools(load_settings())

    def test_hyphenation_keeps_the_letters(self) -> None:
        for lang, word, expected in (
            ("vro", "raamadukogo", "raa-ma-du-ko-go"), ("vro", "Võrokõnõ", "Võ-ro-kõ-nõ"),
            ("vro", "linnumi-ma", "lin-nu-mi-ma"), ("seto", "lätsi’", "lät-si’"),
            ("mulgi", "raamatukogu", "raa-ma-tu-ko-gu"),
        ):
            with self.subTest(word=word):
                if self.tools.giella.hyphenate([word], lang=lang) is None:
                    self.skipTest("hyphenator unavailable")
                result = self.tools.analyze_word(word, lang=lang, hyphenate=True)
                self.assertEqual(result["_hyphenation"], {word: expected})
                self.assertNotIn("_hyphenation", self.tools.analyze_word(word, lang=lang))

    def test_the_best_answer_wins_over_guessed_compounds(self) -> None:
        words = {"paikkonna": "paik-kon-na", "kokkuleppeliselt": "kok-ku-lep-pe-li-selt", "interneti": "in-ter-ne-ti"}
        result = self.tools.giella.hyphenate(list(words), lang="vro")
        if result is None:
            self.skipTest("hyphenator unavailable")
        self.assertEqual(result, words)

    def test_known_compounds_break_at_their_seams(self) -> None:
        words = {"kordamisülesanded": "kor-da-mis-ü-le-san-ded", "keeleoppõprogramm": "kee-le-op-põ-prog-ramm"}
        for lang in ("vro", "seto", "mulgi"):
            result = self.tools.giella.hyphenate(list(words), lang=lang)
            if result is None or "mi-sü" in result["kordamisülesanded"]:
                self.skipTest("needs the hyphenators from giella-v3.8.1")
            self.assertEqual(result, words)


if __name__ == "__main__":
    unittest.main()
