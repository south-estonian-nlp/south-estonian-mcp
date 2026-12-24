"""Every grammar rule marks its own example, offers the fix and explains itself."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from vro_mcp.config import load_settings
from vro_mcp.grammar_rules import PROVEN, REASONS, RULES
from vro_mcp.tools import VroTools

EXAMPLES = json.loads((Path(__file__).parent / "grammar_examples.json").read_text(encoding="utf-8"))


class GrammarRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = VroTools(load_settings())

    def setUp(self) -> None:
        self.enterContext(patch.object(self.tools.giella, "_divvun_availability", return_value={"available": False}))

    def test_examples(self) -> None:
        for lang in ("vro", "seto", "mulgi"):
            available = self.tools.giella.availability(lang=lang)
            if not (available["grammar"]["available"] and available["generator"]["available"]):
                self.skipTest(f"{lang} GiellaLT analyser or generator unavailable")
            for rule, variety, wrong, right in EXAMPLES:
                if variety != lang:
                    continue
                with self.subTest(rule=rule, lang=lang, text=wrong):
                    result = self.tools.grammar_check(wrong, lang=lang, limit=50)
                    found = [error for error in result["errors"] if error["code"] == rule]
                    self.assertEqual(len(found), 1)
                    raw = wrong.encode("utf-16-le")
                    start, end = (2 * position for position in found[0]["span"])
                    self.assertIn(right, [
                        raw[:start].decode("utf-16-le") + fix + raw[end:].decode("utf-16-le")
                        for fix in found[0]["suggestions"]
                    ])
                    self.assertTrue(found[0]["message"])
                    self.assertEqual(result["rules"][rule], {
                        "reason": REASONS[rule], "experimental": rule not in PROVEN[lang],
                    })
                    self.assertEqual(self.tools.grammar_check(right, lang=lang)["errors"], [])

    def test_every_rule_has_an_example(self) -> None:
        self.assertEqual({rule for rule, *_ in EXAMPLES}, set(RULES))
        self.assertEqual(set(REASONS), set(RULES))
