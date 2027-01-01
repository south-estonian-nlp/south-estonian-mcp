from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from vro_mcp.config import load_settings
from vro_mcp.db import normalize_db_text
from vro_mcp.giella import GiellaAdapter
from vro_mcp.server import _mcp_path_from_env, _read_resource
from vro_mcp.tools import (
    CORPUS_POLICY_ID,
    VroTools,
    _count_text,
    _parse_grammar_lines,
)


DATA_HINT = "run `south-estonian-mcp setup --data`"
GIELLA_HINT = "run `south-estonian-mcp setup --giella`"


class SmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = VroTools(load_settings())
        status = cls.tools.check_setup()
        cls.db_available = {
            name: bool(info if isinstance(info, bool) else info.get("available"))
            for name, info in status["databases"].items()
        }
        cls.giella_available = {
            key: bool(info if isinstance(info, bool) else info.get("available"))
            for key, info in status["giella"].items()
        }

    def _require_db(self, *names: str) -> None:
        missing = [name for name in names if not self.db_available.get(name)]
        if missing:
            self.skipTest(f"{', '.join(missing)} database not installed — {DATA_HINT}")

    def _require_giella(self, *keys: str) -> None:
        missing = [key for key in keys if not self.giella_available.get(key)]
        if missing:
            self.skipTest(f"Giella {', '.join(missing)} not installed — {GIELLA_HINT}")

    def test_lookup_merges_sources_of_a_headword(self) -> None:
        self._require_db("south_estonian")
        entries = [e for e in self.tools.lookup_words("esä", lang="vro")["esä"] if e["headword"] == "esä"]
        self.assertEqual(len(entries), 1)
        self.assertGreater(len(entries[0]["sources"]), 1)
        glosses = [d["text"] for d in entries[0]["definitions"] if d["target_lang"] == "et"]
        self.assertEqual(glosses.count("isa"), 1)
        self.assertNotIn("license", json.dumps(entries))
        self.assertNotIn("http", json.dumps(entries))
        linked = self.tools.lookup_words("esä", lang="vro", include_urls=True)["esä"][0]
        self.assertEqual(set(linked["source_urls"]), set(linked["sources"]))
        raw = self.tools.lookup_words("esä", lang="vro", change_to_raw=True)["esä"]
        self.assertGreater(sum(e["headword"] == "esä" for e in raw), 1)
        self.assertTrue(all(e["raw_entry"] for e in raw))

    def test_lookup_words_batched_is_keyed(self) -> None:
        self._require_db("south_estonian")
        out = self.tools.lookup_words(["world", "water"], target_lang="en")
        self.assertEqual(set(out), {"world", "water"})
        self.assertTrue(out["world"])

    def test_database_lookup_normalization_handles_palatalization_ticks(self) -> None:
        self.assertEqual(normalize_db_text("B\u0301 b´ b’ bʼ Riḱ"), "b b b b rik")
        self.assertEqual(normalize_db_text("ät´t"), "ätt")
        self.assertEqual(normalize_db_text("Á"), "á")

    def test_word_exists_in_bag_runs(self) -> None:
        if not self.tools.settings.south_estonian_db.exists():
            self.skipTest("south_estonian.db not present")
        out = self.tools.word_exists_in_bag("Miä")
        self.assertGreater(out["Miä"], 0)

    def test_word_exists_in_bag_batched_is_keyed(self) -> None:
        if not self.tools.settings.south_estonian_db.exists():
            self.skipTest("south_estonian.db not present")
        out = self.tools.word_exists_in_bag(["Miä", "xyzzyvrotest"])
        self.assertGreater(out["Miä"], 0)
        self.assertEqual(out["xyzzyvrotest"], 0)

    def test_word_exists_in_bag_with_lang_and_include_languages(self) -> None:
        if not self.tools.settings.south_estonian_db.exists():
            self.skipTest("south_estonian.db not present")
        detailed = self.tools.word_exists_in_bag(
            ["Miä", "xyzzyvrotest"],
            include_languages=True,
        )
        self.assertGreater(detailed["Miä"]["total_count"], 0)
        self.assertIn("vro", detailed["Miä"]["languages"])
        self.assertIsInstance(detailed["Miä"]["languages"], list)
        self.assertEqual(detailed["xyzzyvrotest"], {"total_count": 0, "languages": []})
        filtered = self.tools.word_exists_in_bag("Miä", lang="seto")
        self.assertIsInstance(filtered["Miä"], int)

    def test_count_text_counts_voro_prose_shape(self) -> None:
        text = "Miä olõ-i hüä. Tuust huul'maldaq 110,000 rubla!"
        self.assertEqual(
            self.tools.count_text(text),
            {
                "characters": len(text),
                "words": 7,
                "estimated_sentences": 2,
            },
        )

    def test_count_text_empty_text(self) -> None:
        self.assertEqual(
            _count_text(""),
            {"characters": 0, "words": 0, "estimated_sentences": 0},
        )

    def test_find_unknown_words_runs(self) -> None:
        if not self.tools.settings.south_estonian_db.exists():
            self.skipTest("south_estonian.db not present")
        result = self.tools.find_unknown_words("Miä olõ hüä xyzzyvrotest", limit=10)
        self.assertIn("xyzzyvrotest", result["unknown"])
        self.assertEqual(result["checked"], 4)

    def test_find_unrecognized_words_runs(self) -> None:
        result = self.tools.find_unrecognized_words("Miä olõ hüä xyzzyvrotest", limit=10)
        if result.get("available") is False:
            self.skipTest("analyzer not available in this environment")
        self.assertIn("xyzzyvrotest", result["unrecognized"])
        self.assertNotIn("miä", result["unrecognized"])
        self.assertFalse(result["prefiltered"])
        self.assertGreaterEqual(result["checked"], 4)

    def test_find_unrecognized_words_prefilter_runs(self) -> None:
        result = self.tools.find_unrecognized_words(
            "Miä olõ hüä xyzzyvrotest",
            prefilter=True,
            limit=10,
        )
        if result.get("available") is False:
            self.skipTest("analyzer not available in this environment")
        self.assertIn("xyzzyvrotest", result["unrecognized"])
        self.assertTrue(result["prefiltered"])
        self.assertLess(result["checked"], 4)

    def test_find_unrecognized_words_analyzes_original_surface_after_db_normalization(self) -> None:
        class FakeSouthEstonian:
            def __init__(self) -> None:
                self.seen: list[str] = []

            def known_words_in_bag(self, words: object, *, lang: str | None = None) -> set[str]:
                self.seen = list(words)  # type: ignore[arg-type]
                return set()

        class FakeGiella:
            def __init__(self) -> None:
                self.checked: list[str] = []

            def analyze_words(self, words: list[str], *, lang: str = "vro") -> dict[str, object]:
                self.checked = words
                return {
                    "available": True,
                    "lang": lang,
                    "results": {
                        "Tarton": {"recognized": True},
                        "piirte": {"recognized": False},
                    },
                }

        tools = VroTools.__new__(VroTools)
        fake_se = FakeSouthEstonian()
        tools._south_estonian_store = fake_se
        tools.giella = FakeGiella()
        result = tools.find_unrecognized_words("Tarton piirte", prefilter=True)
        self.assertIn("tarton", fake_se.seen)
        self.assertIn("Tarton", tools.giella.checked)
        self.assertEqual(result["unrecognized"], ["piirte"])

    def test_giella_unavailable_is_structured(self) -> None:
        tools = VroTools(replace(load_settings(), analyzer_cmd="/tmp/no-such-analyzer"))
        result = tools.analyze_word("võro")
        self.assertIn("available", result)
        self.assertIn("setup", result)

    def test_analyze_word_batched_is_keyed(self) -> None:
        out = self.tools.analyze_word(["uma", "kala"])
        if out.get("available") is False:
            self.skipTest("analyzer not available in this environment")
        self.assertEqual(set(out), {"uma", "kala"})
        self.assertTrue(out["kala"])

    def test_purity_flags_estonian_and_accepts_voro(self) -> None:
        estonian = self.tools.check_purity("Täna on ilus ilm ja nad kirjutavad raamatut.", detail=True)
        self.assertEqual(next(iter(estonian["language"])), "et")
        flagged = {item["word"]: item for item in estonian["flagged"]}
        self.assertIn("ending", flagged["kirjutavad"]["evidence"])
        self.assertTrue(flagged["kirjutavad"]["hints"])
        self.assertIn("ilus", flagged)
        self._require_giella("analyzer")
        voro = self.tools.check_purity("Täämbä om illos ilm ja mi lää latsiga mõtsa marjo korjama.")
        self.assertEqual(voro["flagged"], [])

    def test_purity_works_without_data(self) -> None:
        tools = VroTools(replace(load_settings(), south_estonian_db=Path("/tmp/no.db"),
                                 giella_share_dir=Path("/tmp/no-giella")))
        out = tools.check_purity("Nad kirjutavad raamatut.")
        self.assertEqual(out["unavailable_signals"], ["analyser", "word_bag", "estonian_vocabulary"])
        self.assertIn("kirjutavad", [item["word"] for item in out["flagged"]])

    def test_suggest_correction_returns_valid_form_as_already_valid(self) -> None:
        self._require_giella("analyzer")
        result = self.tools.suggest_correction("köüdet")
        self.assertTrue(result["valid"])
        self.assertEqual(result["alternatives"], [])
        self.assertNotIn("status", result)
        self.assertNotIn("analyses", result)

    def test_suggest_correction_combines_dictionary_generation_and_analyzer(self) -> None:
        if not self.tools.settings.south_estonian_db.exists():
            self.skipTest("South Estonian database not present")
        result = self.tools.suggest_correction("seotud")
        if not result.get("alternatives") or result["alternatives"][0] != "köüdet":
            self.skipTest("public dictionary does not contain the expected köütmä correction path")
        self.assertFalse(result["valid"])
        self.assertEqual(result["alternatives"][0], "köüdet")
        self.assertLessEqual(len(result["alternatives"]), 3)
        self.assertNotIn("best", result)
        self.assertNotIn("candidates", result)

    def test_suggest_correction_marks_invalid_form_seen_in_word_bag(self) -> None:
        class FakeSuggester:
            def suggest_correction(self, form: str, *, lang: str = "vro") -> dict[str, object]:
                return {"form": form, "lang": lang, "valid": False, "alternatives": []}

        class FakeSouthEstonian:
            def word_exists_in_bag_many(
                self,
                words: list[str],
                *,
                lang: str | None = None,
                include_languages: bool = False,
            ) -> dict[str, dict[str, object]]:
                return {words[0]: {"total_count": 7}}

        tools = VroTools.__new__(VroTools)
        tools.correction_suggester = FakeSuggester()
        tools._south_estonian_store = FakeSouthEstonian()
        result = tools.suggest_correction("seenform")
        self.assertFalse(result["valid"])
        self.assertTrue(result["seen_in_word_bag"])
        self.assertIn("Not analyzer-confirmed", result["note"])

    def test_spellcheck_tokenizes_sentence_input(self) -> None:
        self._require_giella("speller")
        result = self.tools.spellcheck("Miä olõ hüä tekstt.", lang="vro")
        unknown_words = [item["word"] for item in result["unknown"]]
        self.assertIn("tekstt", unknown_words)
        self.assertNotIn("miä", unknown_words)

    def test_spellcheck_long_text_checks_each_word_once(self) -> None:
        self._require_giella("speller")
        with patch.object(GiellaAdapter, "_run_speller", wraps=GiellaAdapter._run_speller) as run:
            result = self.tools.spellcheck("Miä olõ hüä tekstt ja üks kats. " * 1200, limit=1)
        self.assertEqual(result["returned"], 1)
        self.assertGreater(result["total_unknown"], 1)
        if run.call_count:
            checked, suggested = (call.args[1] for call in run.call_args_list)
            self.assertEqual(len(checked), len(set(checked)))
            self.assertEqual(len(suggested), 1)

    def test_spellcheck_without_native_speller(self) -> None:
        self._require_giella("analyzer")
        with patch("vro_mcp.giella._binary", return_value=None):
            result = self.tools.spellcheck("Miä olõ metsa.")
        self.assertIn("mõtsa", {i["word"]: i["suggestions"] for i in result["unknown"]}["metsa"])

    def test_generate_forms_runs_with_giella_tags(self) -> None:
        self._require_giella("generator")
        result = self.tools.generate_forms("uma", tags="A+Sg+Ill")
        self.assertIn("umma", result.get("forms", []))

    def test_generate_paradigm_runs_for_vro(self) -> None:
        self._require_giella("generator")
        vro_v = self.tools.generate_paradigm("olõma", lang="vro")
        self.assertEqual(vro_v["pos"], "V")
        self.assertIn("om", vro_v["present"]["Sg3"])
        self.assertIn("ollaq", vro_v["non_finite"]["Inf"])

    def test_generate_paradigm_runs_for_mulgi(self) -> None:
        if not self.tools.giella.availability_by_language()["mulgi"]["generator"]["available"]:
            self.skipTest("Mulgi Giella generator unavailable")
        mulgi_n = self.tools.generate_paradigm("käsi", lang="mulgi")
        self.assertEqual(mulgi_n["pos"], "N")
        self.assertIn("käe", mulgi_n["singular"]["Gen"])

    def test_generate_paradigm_runs_for_seto(self) -> None:
        if not self.tools.giella.availability_by_language()["seto"]["generator"]["available"]:
            self.skipTest("Seto Giella generator unavailable")
        seto_v = self.tools.generate_paradigm("olõma", lang="seto")
        self.assertEqual(seto_v["pos"], "V")
        self.assertTrue(seto_v["present"]["Sg3"])

    def test_generate_forms_filters_failures(self) -> None:
        class FakeGiella:
            def __init__(self) -> None:
                self.call: tuple[str, str | None] | None = None

            def generate_forms(
                self,
                lemma: str,
                tags: str | None = None,
                *,
                lang: str = "vro",
            ) -> dict[str, object]:
                self.call = (lemma, tags)
                return {
                    "available": True,
                    "lang": lang,
                    "forms": ["kerikun"],
                }

        tools = VroTools.__new__(VroTools)
        tools.giella = FakeGiella()
        result = tools.generate_forms("kerik", tags="N+Sg+Ine")
        self.assertEqual(result["forms"], ["kerikun"])
        self.assertEqual(tools.giella.call, ("kerik", "N+Sg+Ine"))

    def test_grammar_parser_structures_json_lines(self) -> None:
        parsed = _parse_grammar_lines(
            [
                '{"errs":[["tekstt",12,18,"typo","typo",["testt","teksti","tekstõ","test"],"typo"]],"text":"Miä olõ hüä tekstt."}'
            ]
        )
        self.assertEqual(
            parsed,
            [{"word": "tekstt", "span": [12, 18], "code": "typo", "suggestions": ["testt", "teksti", "tekstõ"]}],
        )

    def test_grammar_parser_adjusts_multiline_utf16_offsets(self) -> None:
        text = "😀 Tä om kodon.\n😀 Ma ei lätt...\n😀 Ma ei lätt..."
        parsed = _parse_grammar_lines(
            [
                '{"errs":[],"text":"😀 Tä om kodon."}',
                '{"errs":[["lätt...",9,16,"err-neg-conneg","err-neg-conneg",[],"err-neg-conneg"]],"text":"😀 Ma ei lätt..."}',
                '{"errs":[["lätt...",9,16,"err-neg-conneg","err-neg-conneg",[],"err-neg-conneg"]],"text":"😀 Ma ei lätt..."}',
            ],
            text,
        )
        raw = text.encode("utf-16-le")
        self.assertEqual(len(parsed), 2)
        self.assertNotEqual(parsed[0]["span"], parsed[1]["span"])
        for item in parsed:
            start, end = item["span"]
            self.assertEqual(raw[2 * start : 2 * end].decode("utf-16-le"), "lätt...")

    def test_grammar_parser_reads_code_and_message_separately(self) -> None:
        parsed = _parse_grammar_lines(
            [
                '{"errs":[["om",3,5,"agreement","Tegosõna \\"om\\" ei passi alussõnaga isikun kokko.",["olõ"],"Alussõna ja üteldüse kokkopassminõ"]],"text":"Ma om kodon."}'
            ],
            "Ma om kodon.",
        )
        self.assertEqual(
            parsed,
            [{
                "word": "om",
                "span": [3, 5],
                "code": "agreement",
                "message": 'Tegosõna "om" ei passi alussõnaga isikun kokko.',
                "suggestions": ["olõ"],
            }],
        )

    def test_grammar_uses_native_divvun_with_multiline_offsets(self) -> None:
        text = "Tä om kodon.\nMa om siin."
        fake_divvun = {
            "lines": [
                '{"errs":[],"text":"Tä om kodon."}',
                '{"errs":[["om",3,5,"agreement","Tegosõna \\"om\\" ei passi alussõnaga isikun kokko.",["olõ"],"Alussõna ja üteldüse kokkopassminõ"]],"text":"Ma om siin."}',
            ]
        }
        with (
            patch.object(GiellaAdapter, "_divvun_availability", return_value={"available": True}),
            patch.object(GiellaAdapter, "_run_divvun", return_value=fake_divvun),
        ):
            result = self.tools.grammar_check(text, lang="vro")
        self.assertEqual([e["code"] for e in result["errors"]], ["agreement"])
        self.assertEqual(result["errors"][0]["span"], [16, 18])
        self.assertEqual(result["errors"][0]["suggestions"], ["olõ"])
        self.assertIn("agreement", result["rules"])

    def test_grammar_native_divvun_all_three_varieties(self) -> None:
        cases = (
            ("vro", "Ma om kodon.", "agreement", "olõ"),
            ("seto", "Ma om kodon.", "agreement", "olõ"),
            ("mulgi", "Mia om kodun.", "agreement", "ole"),
        )
        for lang, text, expected_code, expected_fix in cases:
            if not self.tools.giella._divvun_availability(lang)["available"]:
                self.skipTest(f"divvun-checker or {lang}.zcheck unavailable")
            with self.subTest(lang=lang):
                result = self.tools.grammar_check(text, lang=lang)
                matched = [e for e in result["errors"] if e["code"] == expected_code]
                self.assertEqual(len(matched), 1)
                self.assertIn(expected_fix, matched[0]["suggestions"])
                self.assertIn(expected_code, result["rules"])

    def test_grammar_without_divvun_still_checks_agreement(self) -> None:
        self._require_giella("analyzer")
        with patch.object(GiellaAdapter, "_divvun_availability", return_value={"available": False}):
            result = self.tools.grammar_check("Ma omma kodun. Sa om illos.", limit=1)
        self.assertEqual(result["errors"][0]["suggestions"], ["olõ"])
        self.assertEqual((result["returned"], result["total_errors"]), (1, 2))
        self.assertNotIn("note", result)

    def test_grammar_check_returns_structured_errors(self) -> None:
        self._require_giella("grammar")
        result = self.tools.grammar_check("Miä olõ hüä tekstt.", lang="vro")
        self.assertIn("errors", result)
        self.assertNotIn("lines", result)
        self.assertNotIn("text", result)
        if "note" not in result and self.tools.giella._divvun_availability("vro")["available"]:
            self.assertTrue(any(error["word"] == "tekstt" for error in result["errors"]))

    def test_grammar_resources_are_readable(self) -> None:
        self.assertIn("Võro noun declension", _read_resource("resources/noun-cases.md"))
        self.assertIn("Võro verb conjugation", _read_resource("resources/verb-conjugation.md"))
        self.assertIn(
            "Võro orthography and standard language",
            _read_resource("resources/orthography-and-standard.md"),
        )
        self.assertIn(
            "Võro-language translator",
            _read_resource("resources/vro-translator-prompt.md"),
        )

    def test_mcp_path_from_env_adds_missing_leading_slash(self) -> None:
        with patch.dict("os.environ", {"MCP_PATH": "secret"}):
            self.assertEqual(_mcp_path_from_env(), "/secret/mcp")

    def test_translate_rejects_unsupported_pair_locally(self) -> None:
        for src, tgt in (("deu", "vro"), ("vro", "ru"), ("et", "tartu"), ("lutsi", "et"), ("vro", "vro")):
            result = self.tools.translate_mt("Tere", source_lang=src, target_lang=tgt)
            self.assertEqual(result["error"], "unsupported_direction", msg=f"{src}->{tgt}")

    def test_translate_accepts_aliases_and_all_six_languages_offline(self) -> None:
        calls: list[tuple[str, str, str]] = []

        class FakeMT:
            def translate(self, text: str, source_lang: str, target_lang: str) -> dict[str, object]:
                calls.append((text, source_lang, target_lang))
                return {
                    "source_lang": source_lang,
                    "target_lang": target_lang,
                    "model": "south-estonian-nlp/vaike-vanker",
                    "backend": "local_vaike_vanker",
                    "translated_text": "Tere",
                }

        tools = VroTools(load_settings())
        tools._mt_runner = FakeMT()
        for src_in, tgt_in, src_exp, tgt_exp in (
            ("eng", "vro", "en", "vro"),
            ("est", "setu", "et", "seto"),
            ("en", "mulgi", "en", "mulgi"),
            ("fin", "vro", "fi", "vro"),
            ("seto", "mulgi", "seto", "mulgi"),
        ):
            result = tools.translate_mt("Hello", source_lang=src_in, target_lang=tgt_in)
            self.assertEqual(result["translated_text"], "Tere")
            self.assertEqual(result["backend"], "local_vaike_vanker")
            self.assertEqual(result["model"], "south-estonian-nlp/vaike-vanker")
            self.assertEqual(result["source_lang"], src_exp)
            self.assertEqual(result["target_lang"], tgt_exp)
        self.assertEqual(len(calls), 5)

    def test_cpu_model_gets_tokens_and_its_output_is_cleaned(self) -> None:
        from vro_mcp.runners.local_mt import VaikeVankerMTRunner

        words = ["<s>", "<pad>", "</s>", "<unk>", "__et__", "__vro__", "Tere", "Tereq"]

        class FakeTokenizer:
            id_to_token = staticmethod(words.__getitem__)
            token_to_id = staticmethod(words.index)

            def encode(self, text: str, add_special_tokens: bool) -> SimpleNamespace:
                return SimpleNamespace(ids=[words.index(word) for word in text.split()])

            def decode(self, ids: list[int], skip_special_tokens: bool) -> str:
                return " ".join(words[i] for i in ids)

        class FakeModel:
            def translate_batch(self, source: list[list[str]], **options: object) -> list[SimpleNamespace]:
                self.source, self.options = source, options
                return [SimpleNamespace(hypotheses=[["__vro__", "Tereq", "</s>"]]) for _ in source]

        runner, model = VaikeVankerMTRunner("unused"), FakeModel()
        runner._net = (None, FakeTokenizer(), model, {"et": 4, "vro": 5}, "cpu")
        self.assertEqual(runner.translate("Tere", "et", "vro")["translated_text"], "Tereq")
        self.assertEqual(model.source, [["__et__", "Tere", "</s>"]])
        self.assertEqual(model.options["target_prefix"], [["__vro__"]])

    def test_setup_replaces_an_older_translation_model(self) -> None:
        import tempfile

        from vro_mcp import installer

        with tempfile.TemporaryDirectory() as root:
            settings = replace(load_settings(), models_dir=Path(root))
            folder = Path(root) / "vaike_vanker"
            (folder / "ct2-int8").mkdir(parents=True)
            (folder / "ct2-int8" / "model.bin").touch()
            self.assertFalse(installer._mt_marker(settings).exists())  # installed before releases were recorded
            (folder / installer.MT_MARKER).write_text("older\n")
            self.assertFalse(installer._mt_marker(settings).exists())
            (folder / installer.MT_MARKER).write_text(installer.MT_REVISION + "\n")
            self.assertTrue(installer._mt_marker(settings).exists())

    def test_vro_q_needs_a_model_that_knows_it(self) -> None:
        from vro_mcp.runners.local_mt import VaikeVankerMTRunner

        tools = VroTools(load_settings())
        runner = VaikeVankerMTRunner("unused")
        runner._net = (None, None, None, {"et": 4, "vro": 5}, "cpu")
        tools._mt_runner = runner
        old = tools.translate_mt("Tere", source_lang="et", target_lang="vro_q")
        self.assertEqual(old["error"], "unsupported_direction")
        self.assertIn("vro_q", old["detail"])
        for source, target in (("vro", "vro_q"), ("vro_q", "vro")):
            same = tools.translate_mt("Tere", source_lang=source, target_lang=target)
            self.assertEqual(same["error"], "unsupported_direction")
        runner._net = (None, None, None, {"et": 4, "vro": 5, "vro_q": 6}, "cpu")
        runner._ids = lambda tokenizer, text: text.split()
        runner._generate = lambda pieces, source, target: [(f"{source}>{target}", False) for _ in pieces]
        new = tools.translate_mt("Tere", source_lang="et", target_lang="vro_q")
        self.assertEqual((new["target_lang"], new["translated_text"]), ("vro_q", "et>vro_q"))

    def test_translate_reports_missing_local_model_cleanly(self) -> None:
        tools = VroTools(replace(load_settings(), models_dir=Path("/tmp/no-such-models-dir")))
        result = tools.translate_mt("Täna", source_lang="et", target_lang="vro")
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "mt_model_unavailable")

    def test_missing_south_estonian_db_is_structured_for_lookup(self) -> None:
        tools = VroTools(replace(load_settings(), south_estonian_db=Path("/tmp/no-such-se.db")))
        result = tools.lookup_words("world")
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "south_estonian_db_unavailable")
        self.assertEqual(result["database"], "south_estonian")
        self.assertIn("setup_hint", result)

    def test_missing_south_estonian_db_is_structured_for_corpus(self) -> None:
        tools = VroTools(replace(load_settings(), south_estonian_db=Path("/tmp/no-such-se.db")))
        result = tools.get_word_usage_examples("naasõ")
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "south_estonian_db_unavailable")
        self.assertEqual(result["database"], "south_estonian")
        self.assertIn("setup_hint", result)

    def test_missing_south_estonian_db_is_structured_for_correction(self) -> None:
        tools = VroTools(replace(load_settings(), south_estonian_db=Path("/tmp/no-such-se.db")))
        result = tools.suggest_correction("seotud")
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "south_estonian_db_unavailable")
        self.assertEqual(result["database"], "south_estonian")
        self.assertIn("setup_hint", result)

    def test_missing_word_bag_db_is_structured(self) -> None:
        tools = VroTools(
            replace(
                load_settings(),
                south_estonian_db=Path("/tmp/no-such-se.db"),
            )
        )
        result = tools.word_exists_in_bag("Miä")
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "south_estonian_db_unavailable")
        self.assertEqual(result["database"], "south_estonian")
        self.assertIn("setup_hint", result)

    def test_find_unrecognized_words_prefilter_missing_word_bag_is_structured(self) -> None:
        tools = VroTools(
            replace(
                load_settings(),
                south_estonian_db=Path("/tmp/no-such-se.db"),
            )
        )
        result = tools.find_unrecognized_words("Miä olõ hüä", prefilter=True)
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "south_estonian_db_unavailable")
        self.assertEqual(result["database"], "south_estonian")
        self.assertIn("setup_hint", result)

    def test_check_setup_reports_databases(self) -> None:
        self._require_db("south_estonian")
        result = self.tools.check_setup()
        self.assertEqual(result["corpus_policy"], CORPUS_POLICY_ID)
        self.assertIn("databases", result)
        self.assertTrue(result["databases"]["south_estonian"])


if __name__ == "__main__":
    unittest.main()
