"""Words that are known only from texts must not get in the way of proper readings."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vro_mcp.tools import _lemmas

ZCHECK = Path(__file__).resolve().parents[1] / "data/giella-share/voikko/4/vro.zcheck"


def test_plain_text_word_has_no_dictionary_form():
    assert _lemmas(["konkurssi\tkonkurssi+X\t0"]) == []
    assert _lemmas(["autoga\tauto+N+Sg+Com\t0", "autoga\tautoga+X\t0"]) == ["auto"]


@pytest.mark.skipif(not (shutil.which("divvun-checker") and ZCHECK.exists()), reason="needs divvun-checker and vro.zcheck")
def test_grammar_rules_still_see_listed_words():
    sentences = {
        "Latsõq om kodon.": "noun-verb-number",
        "Tä sõit vahtsõga autoga.": "attribute-comitative",
        "Mu maja om kõgõ illos.": "superlative",
    }
    run = subprocess.run(["divvun-checker", "-a", str(ZCHECK)], input="\n".join(sentences) + "\n", capture_output=True, text=True)
    found = {d["text"]: [e[3] for e in d["errs"]] for d in map(json.loads, run.stdout.splitlines())}
    assert {text: code in found[text] for text, code in sentences.items()} == dict.fromkeys(sentences, True)
