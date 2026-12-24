from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import patch

from vro_mcp import langid, server
from vro_mcp.cognates import split_by_stem
from vro_mcp.output import fit


class OutputTests(unittest.TestCase):
    def test_shortened_output_is_valid_and_keeps_whole_items(self) -> None:
        value = {"a": [{"text": f"õ{i}" * 40} for i in range(50)], "b": [{"text": "x"}]}
        for size in (1000, 3000, 5000):
            text = fit(value, size)
            self.assertLessEqual(len(text), size)
            out = json.loads(text)
            self.assertEqual(out["a"], value["a"][: len(out["a"])])
            self.assertEqual(out["_truncated"]["omitted"], {"a": 50 - len(out["a"])})
        self.assertEqual(json.loads(fit(value, 100_000)), value)
        self.assertNotIn(": ", fit({"a": [1, 2]}))

    def test_server_answers_with_text_and_max_chars(self) -> None:
        big = {"mõts": [{"headword": "mõts" * 50, "n": i} for i in range(200)]}

        async def call(**arguments: object) -> str:
            mcp = server.create_server()
            result = await mcp.call_tool("lookup_words", {"words": "mõts", **arguments})
            blocks = getattr(result, "content", result)
            return blocks[0].text

        with patch.object(server.tools, "lookup_words", return_value=big):
            short, full = asyncio.run(call()), asyncio.run(call(max_chars=200_000))
        self.assertLessEqual(len(short), 20_000)
        self.assertIn("_truncated", json.loads(short))
        self.assertEqual(json.loads(full), big)

    def test_legacy_tools_are_gone(self) -> None:
        async def names() -> set[str]:
            tools = await server.create_server().list_tools()
            return {tool.name for tool in getattr(tools, "tools", tools)}

        self.assertFalse(asyncio.run(names()) & {
            "lookup_word", "find_usage_examples", "lint_estonian_leakage", "find_estonian_leakage",
            "spellcheck_vro", "grammar_check_vro", "translate_vro", "check_purity_with_rules",
        })


class LangidTests(unittest.TestCase):
    def test_identifies_and_tags(self) -> None:
        model = langid.load()
        # Values from the JavaScript version of the model.
        label, probability = model.identify("Täna on ilus ilm ja me läheme lastega metsa.")[0]
        self.assertEqual(label, "et")
        self.assertGreater(probability, 0.6)
        self.assertEqual(model.identify("123 !"), [])
        self.assertEqual([w for w, _ in model.tag_words("tä' om’ hüä")], ["tä'", "om’", "hüä"])


class CognateTests(unittest.TestCase):
    def test_split_by_stem(self) -> None:
        out = split_by_stem({"tartu": ["mõts", "varik"], "mulgi": ["mets"]}, "mõts")
        self.assertEqual(out["cognates"]["tartu"], ["mõts"])
        self.assertEqual(out["same_meaning"]["tartu"], ["varik"])


if __name__ == "__main__":
    unittest.main()
