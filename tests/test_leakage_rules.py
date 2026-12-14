"""Regression tests for patched South Estonian leakage rulesets."""
from __future__ import annotations

import unittest

from vro_mcp.estonian_leakage import EstonianLeakageLinter


class TestPatchedLeakageRules(unittest.TestCase):
    def test_voro_false_positives_suppressed_and_true_leaks_caught(self) -> None:
        linter = EstonianLeakageLinter(lang="vro")
        # Authentic Võro forms that must NOT be flagged
        fp_words = [
            "inämb", "suurõmb", "parõmb", "vanõmb",
            "liina", "sanna", "Vahtsõliina",
            "vasta", "kõrda", "Uusvada",
            "kolmas", "Toomas", "kirmas",
            "massin", "klassin", "Karilatsin",
            "ilvesse", "kotusse",
        ]
        res = linter.lint_words(fp_words)
        for w in fp_words:
            self.assertEqual(res[w], [], f"False positive on authentic Võro word: {w!r}")

        # True Standard Estonian leaks that MUST still be flagged with rule_id
        true_leaks = {
            "avatud": "EST_PASSIVE_PAST_TUD_DUD",
            "saanud": "EST_ACTIVE_PAST_NUD",
            "tulevad": "EST_3PL_PRESENT_VAD",
            "peetakse": "EST_IMPERSONAL_TAKSE_DAKSE",
            "pole": "EST_NEG_POLE_POLNUD",
            "elab": "EST_3SG_PRESENT_B",
        }
        leak_res = linter.lint_words(list(true_leaks))
        for w, expected_id in true_leaks.items():
            ids = {m["rule_id"] for m in leak_res[w]}
            self.assertIn(expected_id, ids, f"Expected {expected_id} on {w!r}, got {leak_res[w]}")

    def test_mulgi_karksin_not_flagged_as_conditional(self) -> None:
        linter = EstonianLeakageLinter(lang="mulgi")
        res = linter.lint_words(["Karksin", "teeksin"])
        self.assertEqual(res["Karksin"], [])
        self.assertEqual(res["teeksin"][0]["rule_id"], "EST_CONDITIONAL_PERSONAL")

    def test_seto_kuusse_and_inamb_not_flagged(self) -> None:
        linter = EstonianLeakageLinter(lang="seto")
        res = linter.lint_words(["küüsse", "inämb", "kolmas", "tulevad"])
        self.assertEqual(res["küüsse"], [])
        self.assertEqual(res["inämb"], [])
        self.assertEqual(res["kolmas"], [])
        self.assertEqual(res["tulevad"][0]["rule_id"], "EST_3PL_PRESENT_VAD")


if __name__ == "__main__":
    unittest.main()
