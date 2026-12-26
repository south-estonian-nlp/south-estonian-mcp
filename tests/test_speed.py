"""Speed shortcuts must not change any answer."""
import sys
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from vro_mcp import combinations, giella
from vro_mcp.config import load_settings
from vro_mcp.tools import VroTools

# Stands in for divvun-checker: one JSON line per input line, and it stops on "crash".
FAKE = """
import json, os, sys
for line in sys.stdin:
    text = line.rstrip("\\n")
    if text == "crash":
        sys.exit(1)
    if text == "hang":
        import time; time.sleep(30)
    print(json.dumps({"errs": [], "text": text, "pid": os.getpid()}), flush=True)
"""


@pytest.fixture
def adapter(tmp_path):
    (tmp_path / "voikko/4").mkdir(parents=True)
    (tmp_path / "voikko/4/vro.zcheck").write_bytes(b"1")
    item = giella.GiellaAdapter("", "", "", "", giella_share_dir=tmp_path)
    with patch.object(item, "_divvun_command", return_value=[sys.executable, "-c", FAKE]):
        yield item
    item.close()


def _pid(lines):
    return lines[-1].split('"pid": ')[1]


def test_checker_is_reused_and_keeps_lines_apart(adapter):
    first = adapter._ask_checker("üts\n\nkats", "vro")
    second = adapter._ask_checker("kolm", "vro")
    assert [line.split('"text": ')[1].split(",")[0] for line in first] == ['"\\u00fcts"', '""', '"kats"']
    assert len(second) == 1 and _pid(first) == _pid(second)


def test_long_text_does_not_block(adapter):
    assert len(adapter._ask_checker("sõna " * 20 + "\n" + "rida\n" * 60_000, "vro")) == 60_002


def test_checker_restarts_after_a_crash_and_when_its_file_changes(adapter, tmp_path):
    first = _pid(adapter._ask_checker("a", "vro"))
    assert adapter._ask_checker("crash", "vro") is None
    second = _pid(adapter._ask_checker("a", "vro"))
    import os
    os.utime(tmp_path / "voikko/4/vro.zcheck", ns=(1, 1))
    assert len({first, second, _pid(adapter._ask_checker("a", "vro"))}) == 3


def test_checker_that_hangs_is_stopped():
    import os
    checker = giella._Checker([sys.executable, "-c", FAKE], dict(os.environ))
    assert checker.lines("hang", timeout=0.5) is None
    checker.stop()


def test_native_checker_gives_the_same_lines_as_a_fresh_run():
    adapter = VroTools(load_settings()).giella
    if not adapter._divvun_availability("vro")["available"]:
        pytest.skip("divvun-checker or vro.zcheck unavailable")
    try:
        for text in ("Ma lää kodo.", "Ma olõ kodoh.\n\nTimä tulõ-i, \"jah\"", ""):
            with patch.object(adapter, "_ask_checker", return_value=None):
                fresh = adapter._run_divvun(text)
            assert adapter._run_divvun(text) == fresh
    finally:
        adapter.close()


def test_combinations_are_counted_once_per_word():
    tools = VroTools(replace(load_settings(), analyzer_cmd="/tmp/no-such", generator_cmd="/tmp/no-such"))
    from contextlib import nullcontext
    tools._south_estonian_store = SimpleNamespace(_file_signature=lambda: (1, 1), _connection=lambda: nullcontext(None))
    found = {"occurrences": 9, "combinations": [{"word": str(i)} for i in range(30)]}
    with patch.object(tools._word_background, "get", return_value=({}, 1)), \
            patch.object(combinations, "combinations", return_value=found) as count:
        assert len(tools.find_word_combinations("vesi", limit=2)["combinations"]) == 2
        assert len(tools.find_word_combinations("vesi", limit=20)["combinations"]) == 20
        assert count.call_count == 1
        tools.find_word_combinations("vesi", lang="seto")
        assert count.call_count == 2


def test_lint_keeps_the_order_of_checks():
    tools = VroTools(load_settings())
    with patch.object(tools, "spellcheck", return_value={"unknown": [], "returned": 0, "total_unknown": 0}), \
            patch.object(tools, "grammar_check", return_value={"errors": [], "returned": 0, "total_errors": 0}):
        assert tools.lint_text("Ma lää.", checks=["grammar", "spell"])["checks_run"] == ["grammar", "spell"]
