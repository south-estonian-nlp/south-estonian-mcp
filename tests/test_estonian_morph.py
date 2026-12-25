import unittest

from vro_mcp import estonian_morph
from vro_mcp.tools import _south_estonian_lemmas


class GiellaTagMappingTests(unittest.TestCase):
    def test_nominal_cases(self):
        self.assertEqual(estonian_morph.giella_tags("S", "sg ill"), ["N+Sg+Ill"])
        self.assertEqual(estonian_morph.giella_tags("S", "adt"), ["N+Sg+Ill"])
        self.assertEqual(estonian_morph.giella_tags("A", "pl kom"), ["A+Pl+Com"])
        self.assertEqual(estonian_morph.giella_tags("H", "sg in"), ["N+Prop+Sg+Ine", "N+Sg+Ine"])

    def test_verb_forms_including_ambiguous_ones(self):
        self.assertEqual(estonian_morph.giella_tags("V", "n"), ["V+Act+Ind+Prs+Sg1"])
        self.assertEqual(estonian_morph.giella_tags("V", "sid"), ["V+Act+Ind+Prt+Sg2", "V+Act+Ind+Prt+Pl3"])
        self.assertEqual(estonian_morph.giella_tags("V", "ma"), ["V+Inf/mA", "V+Ma"])

    def test_unsupported_classes_return_nothing(self):
        self.assertEqual(estonian_morph.giella_tags("D", ""), [])
        self.assertEqual(estonian_morph.giella_tags("P", "sg n"), [])
        self.assertEqual(estonian_morph.giella_tags("V", "vat"), [])


class LemmaCandidateTests(unittest.TestCase):
    def test_exact_estonian_gloss_or_identical_headword_only(self):
        entries = [
            {"headword": "kerik", "matched_via": "definition", "definitions": [{"target_lang": "et", "text": "kirik"}]},
            {"headword": "jumala.orjus", "matched_via": "definition",
             "definitions": [{"target_lang": "et", "text": "jumalateenistus; kirik"}]},
            {"headword": "kerikuõpetaja", "matched_via": "fts",
             "definitions": [{"target_lang": "et", "text": "kirikuõpetaja"}]},
            {"headword": "kirik", "matched_via": "headword", "definitions": []},
        ]
        self.assertEqual(_south_estonian_lemmas("kirik", entries), ["kerik", "jumalaorjus", "kirik"])


@unittest.skipUnless(estonian_morph.availability()["available"], "Vabamorf (estnltk wheel) not installed")
class VabamorfTests(unittest.TestCase):
    def test_analyze_returns_lemma_and_form(self):
        self.assertIn({"lemma": "kirik", "pos": "S", "form": "sg ill"}, estonian_morph.analyze("kirikusse"))
        self.assertEqual(estonian_morph.analyze("xqzt"), [])


if __name__ == "__main__":
    unittest.main()
