from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import grammar_rules
from .tokenization import tokenize

GIELLA_LANGS: tuple[str, ...] = ("vro", "mulgi", "seto")

_GIELLA_LANG_ALIASES: dict[str, str] = {
    "vro": "vro",
    "voro": "vro",
    "võro": "vro",
    "voru": "vro",
    "võru": "vro",
    "mulgi": "mulgi",
    "mulk": "mulgi",
    "seto": "seto",
    "setu": "seto",
}

GIELLA_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "vro": ("analyzer", "generator", "speller", "grammar"),
    "mulgi": ("analyzer", "generator", "speller", "grammar"),
    "seto": ("analyzer", "generator", "speller", "grammar"),
}


def normalize_giella_lang(lang: str | None = None) -> str:
    if lang is None:
        return "vro"
    key = str(lang).strip().casefold()
    resolved = _GIELLA_LANG_ALIASES.get(key)
    if resolved is None:
        raise ValueError(
            f"Unsupported GiellaLT language {lang!r}. Expected one of: {', '.join(GIELLA_LANGS)}."
        )
    return resolved


_FST_FILES = {"analyzer": "analyser-gt-desc.hfstol", "generator": "generator-gt-norm.hfstol"}
_HYPHENATOR = "hyphenator-gt-desc.hfstol"
_SETUP_HINT = "Run `south-estonian-mcp setup --giella` to download the GiellaLT files."
_LOCAL_BINS = (Path(__file__).resolve().parents[3] / ".tools/apertium/bin",)
_NOT_IN_LEXICON = re.compile(r'^"(.+)" is NOT in the lexicon')
_SUGGESTION = re.compile(r"^(.+?)\s+(-?\d+(?:\.\d+)?)$")
_ALPHABET = "abdeghijklmnoprstuvõäöüqšž'"


def _binary(name: str) -> str | None:
    """A GiellaLT command-line tool on PATH, or in `.tools` next to this repository."""
    found = shutil.which(name)
    if found:
        return found
    for bin_dir in _LOCAL_BINS:
        local = bin_dir / name
        if os.access(local, os.X_OK):
            return str(local)
    return None


class _Fst:
    """An optimized-lookup transducer, run in process so no system package is needed."""

    def __init__(self, path: Path) -> None:
        import pyhfst

        self._lock = threading.Lock()
        self._fst = pyhfst.HfstInputStream(str(path)).read()

    def lines(self, item: str) -> list[str]:
        """Results in the `input<TAB>output<TAB>weight` format of hfst-optimized-lookup."""
        with self._lock:
            found = self._fst.lookup(item)
        if not found:
            return [f"{item}\t{item}\t+?"]
        return [f"{item}\t{form.replace('@_EPSILON_SYMBOL_@', '')}\t{weight:g}" for form, weight in found]


@lru_cache(maxsize=12)
def _load_fst(path: Path, _mtime: int) -> _Fst:
    return _Fst(path)


class _Checker:
    """One running divvun-checker. Starting it means loading a large file, so it is kept between texts."""

    def __init__(self, command: list[str], env: dict[str, str]) -> None:
        self._count = 0
        self._process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
        )

    def lines(self, text: str, timeout: float = 60) -> list[str] | None:
        """The checker's output for a text, or None when it stopped or took too long."""
        process = self._process
        assert process.stdin and process.stdout
        self._count += 1
        mark = f"zqx{self._count}"
        while mark in text:
            mark += "x"
        data = f"{text}\n{mark}\n".encode("utf-8", "replace")

        def send() -> None:
            try:
                process.stdin.write(data)
                process.stdin.flush()
            except (OSError, ValueError):
                pass  # it stopped, so the reader below gets the end of the output

        # Written from a thread, because the checker answers before it has read a long text.
        threading.Thread(target=send, daemon=True).start()
        timer = threading.Timer(timeout, process.kill)
        timer.start()
        out: list[str] = []
        try:
            for raw in process.stdout:
                line = raw.decode("utf-8", "replace").rstrip("\n")
                try:
                    if json.loads(line).get("text") == mark:
                        return out
                except (ValueError, AttributeError):
                    pass
                if line.strip():
                    out.append(line)
            return None
        finally:
            timer.cancel()

    def stop(self) -> None:
        self._process.kill()
        self._process.wait()
        for pipe in (self._process.stdin, self._process.stdout):
            try:
                pipe.close()  # type: ignore[union-attr]
            except OSError:
                pass


@dataclass(frozen=True)
class CommandSpec:
    name: str
    command: str
    env_var: str
    setup_hint: str


class GiellaAdapter:
    def __init__(
        self,
        analyzer_cmd: str,
        generator_cmd: str,
        speller_cmd: str,
        grammar_cmd: str,
        *,
        giella_share_dir: Path | None = None,
    ):
        self.giella_share_dir = giella_share_dir
        self.commands = {
            "analyzer": CommandSpec(
                "analyzer",
                analyzer_cmd,
                "VRO_ANALYZER_CMD",
                _SETUP_HINT,
            ),
            "generator": CommandSpec(
                "generator",
                generator_cmd,
                "VRO_GENERATOR_CMD",
                _SETUP_HINT,
            ),
            "speller": CommandSpec(
                "speller",
                speller_cmd,
                "VRO_SPELLER_CMD",
                _SETUP_HINT,
            ),
            "grammar": CommandSpec(
                "grammar",
                grammar_cmd,
                "VRO_GRAMMAR_CMD",
                "Needs divvun-checker (Linux package divvun-gramcheck) and voikko/4/{vro,seto,mulgi}.zcheck.",
            ),
        }
        self._availability_cache: dict[tuple[str, str], dict[str, Any]] = {}
        self._availability_lock = threading.Lock()
        self._checkers: dict[str, tuple[int, _Checker]] = {}  # one idle checker per language, with its file's date
        self._checkers_lock = threading.Lock()

    def analyze_words(self, words: list[str], *, lang: str = "vro") -> dict[str, Any]:
        """Analyze many words in ONE analyzer process. Results are keyed by the
        surface form (the analyzer echoes it as the first tab-column)."""
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"available": False, "error": "invalid_parameter", "detail": str(exc), "results": {}}

        spec = self.commands["analyzer"]
        availability = self._availability_for(spec, lang=canon_lang)
        if not availability["available"]:
            return {"available": False, "lang": canon_lang, "setup": availability, "results": {}}

        cleaned = [w.strip() for w in words if w and w.strip()]
        if not cleaned:
            return {"available": True, "lang": canon_lang, "results": {}}

        failure, stdout, stderr, code = self._lookup(spec, cleaned, canon_lang)
        if failure:
            return {**failure, "results": {}}

        grouped: dict[str, list[str]] = {}
        for line in stdout.splitlines():
            if not line.strip():
                continue
            surface = line.split("\t", 1)[0]
            grouped.setdefault(surface, []).append(line)

        results: dict[str, Any] = {}
        for word in cleaned:
            lines = grouped.get(word, [])
            # A word is unrecognized when its only analysis line ends in "+?".
            recognized = any(not line.rstrip().endswith("+?") for line in lines)
            results[word] = {
                "available": True,
                "recognized": recognized,
                "lines": lines,
                "output": "\n".join(lines),
            }
        return {
            "available": True,
            "lang": canon_lang,
            "exit_code": code,
            "results": results,
            "stderr": stderr.strip(),
        }

    def _lookup(
        self, spec: CommandSpec, items: list[str], lang: str,
    ) -> tuple[dict[str, Any] | None, str, str, int]:
        """Run an FST over items: the configured command, or the transducer in process."""
        if not spec.command:
            path = self._model(_FST_FILES[spec.name], lang)
            fst = _load_fst(path, path.stat().st_mtime_ns)
            return None, "\n".join(line for item in items for line in fst.lines(item)), "", 0
        try:
            done = subprocess.run(
                shlex.split(spec.command), input="\n".join(items) + "\n", text=True, capture_output=True,
                timeout=60, check=False, env=self._env_for_lang(lang),
            )
        except OSError as exc:
            self._invalidate_availability(spec.name, lang)
            return {"available": False, "lang": lang, "setup": self._unavailable(spec, str(exc), lang=lang)}, "", "", 1
        except subprocess.TimeoutExpired:
            return {"available": False, "lang": lang, "error": f"{spec.name} timed out after 60 seconds"}, "", "", 1
        return None, done.stdout, done.stderr, done.returncode

    def hyphenate(self, words: list[str], *, lang: str = "vro") -> dict[str, str] | None:
        """Words with a hyphen at every syllable break, or None when the hyphenator is not installed."""
        path = self._model(_HYPHENATOR, normalize_giella_lang(lang))
        if not path.is_file():
            return None
        fst = _load_fst(path, path.stat().st_mtime_ns)
        out: dict[str, str] = {}
        for word in words:
            # The lowest weight is best, and the transducer does not sort its answers.
            found = [line.split("\t") for line in fst.lines(word)]
            best = min(found, key=lambda f: float("inf") if f[2] == "+?" else float(f[2]))[1]
            best = best.replace("#", "-")  # "#" is a compound boundary
            letters = iter(word)  # keep the writer's own capitals and apostrophes
            same_length = len(best.replace("-", "")) == len(word.replace("-", ""))
            out[word] = "".join(
                "-" if mark == "-" else next(c for c in letters if c != "-") for mark in best
            ) if same_length else word
        return out

    def _model(self, name: str, lang: str) -> Path:
        root = self.giella_share_dir or Path("giella-share")
        if name.endswith(".zhfst"):
            return root / "voikko" / "3" / name
        if name.endswith(".zcheck"):
            return root / "voikko" / "4" / name
        return root / "giella" / lang / name

    def generate_forms(self, lemma: str, tags: str | None = None, *, lang: str = "vro") -> dict[str, Any]:
        query = lemma.strip() + (f"+{tags.strip()}" if tags else "")
        result = self.generate_many([query], lang=lang)
        return {**result, "forms": result.get("results", {}).get(query, [])}

    def generate_many(
        self,
        queries: list[str],
        *,
        lang: str = "vro",
    ) -> dict[str, Any]:
        """Generate forms for many `lemma+tags` strings in ONE generator process.
        Results are keyed by the input analysis string."""
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"available": False, "error": "invalid_parameter", "detail": str(exc), "results": {}}

        spec = self.commands["generator"]
        availability = self._availability_for(spec, lang=canon_lang)
        if not availability["available"]:
            return {"available": False, "lang": canon_lang, "setup": availability, "results": {}}

        cleaned = [q.strip() for q in queries if q and q.strip()]
        if not cleaned:
            return {"available": True, "lang": canon_lang, "results": {}}

        failure, stdout, stderr, code = self._lookup(spec, cleaned, canon_lang)
        if failure:
            return {**failure, "results": {}}

        grouped: dict[str, list[str]] = {}
        for line in stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            key = parts[0].strip()
            form = parts[1].strip()
            if len(parts) >= 3 and parts[2].strip() != "0":
                continue
            if not form or form.endswith("+?"):
                continue
            bucket = grouped.setdefault(key, [])
            if form not in bucket:
                bucket.append(form)

        return {
            "available": True,
            "lang": canon_lang,
            "exit_code": code,
            "results": {q: grouped.get(q, []) for q in cleaned},
            "stderr": stderr.strip(),
        }

    def spellcheck(self, text: str, *, lang: str = "vro", limit: int = 10) -> dict[str, Any]:
        """Unknown words of a text, with ranked suggestions for the first `limit`.

        Checking a word is instant but searching for suggestions takes about a
        tenth of a second, so each word is checked once and only the reported
        words get suggestions.
        """
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"available": False, "error": "invalid_parameter", "detail": str(exc)}
        spec = self.commands["speller"]
        availability = self._availability_for(spec, lang=canon_lang)
        if not availability["available"]:
            return {"available": False, "lang": canon_lang, "setup": availability}
        words = list(dict.fromkeys(re.sub("['ʼ´’‘]", "'", w.lower()) for w in tokenize(text)))
        binary = _binary("hfst-ospell")
        try:
            if binary:
                command = [binary, str(self._model(f"{canon_lang}.zhfst", canon_lang))]
                output = self._run_speller(command, words)
                unknown = [m[1] for line in output if (m := _NOT_IN_LEXICON.match(line))]
                found = self._run_speller([*command[:1], "-S", command[1]], unknown[:limit])
                suggestions = self._parse_suggestions(found)
            else:
                known = self.analyze_words(words, lang=canon_lang)["results"]
                unknown = [w for w in words if not known[w]["recognized"]]
                suggestions = {w: self._nearby_words(w, canon_lang) for w in unknown[:limit]}
        except subprocess.TimeoutExpired:
            return {"available": False, "lang": canon_lang, "error": "speller timed out after 60 seconds"}
        return {
            "available": True,
            "lang": canon_lang,
            "unknown": [{"word": w, "suggestions": suggestions.get(w, [])} for w in unknown[:limit]],
            "total_unknown": len(unknown),
        }

    @staticmethod
    def _run_speller(command: list[str], words: list[str]) -> list[str]:
        if not words:
            return []
        return subprocess.run(
            command, input="\n".join(words) + "\n", text=True, capture_output=True, timeout=60, check=True,
        ).stdout.splitlines()

    @staticmethod
    def _parse_suggestions(lines: list[str]) -> dict[str, list[tuple[str, float]]]:
        out: dict[str, list[tuple[str, float]]] = {}
        current: list[tuple[str, float]] = []
        for line in lines:
            if unknown := _NOT_IN_LEXICON.match(line):
                current = out.setdefault(unknown[1], [])
            elif not line.startswith("Corrections for ") and (hit := _SUGGESTION.match(line.strip())):
                current.append((hit[1], float(hit[2])))
        return out

    def _nearby_words(self, word: str, lang: str) -> list[tuple[str, float]]:
        """Analysable words one edit away, for installs without hfst-ospell."""
        cuts = [(word[:i], word[i:]) for i in range(len(word) + 1)]
        edits = [a + b[1:] for a, b in cuts if b]
        edits += [a + b[1] + b[0] + b[2:] for a, b in cuts if len(b) > 1]
        edits += [a + c + b[1:] for a, b in cuts if b for c in _ALPHABET]
        edits += [a + c + b for a, b in cuts for c in _ALPHABET]
        edits = [e for e in dict.fromkeys(edits) if len(e) > 1 and e != word]
        results = self.analyze_words(edits, lang=lang)["results"]
        good = [e for e in edits if any("+Err" not in x and "+Use/NG" not in x and not x.endswith("+?")
                                        for x in results[e]["lines"])]
        vowels = set("aeiouõäöü")

        def cost(form: str) -> tuple[int, int]:
            swapped = [(x, y) for x, y in zip(word, form) if x != y]
            same_kind = len(form) == len(word) and len(swapped) == 1 and {*swapped[0]} <= vowels
            return (0 if same_kind else 1, abs(len(form) - len(word)))

        return [(form, 10.0 + sum(cost(form))) for form in sorted(good, key=cost)[:10]]

    def grammar_check(self, text: str, *, lang: str = "vro") -> dict[str, Any]:
        """Run the native GiellaLT Divvun grammar checker (.zcheck) when available,
        falling back to the pure-FST rule engine when divvun-checker is not installed."""
        try:
            canon_lang = normalize_giella_lang(lang)
        except ValueError as exc:
            return {"available": False, "error": "invalid_parameter", "detail": str(exc)}

        divvun: dict[str, Any] | None = None
        if self._divvun_availability(canon_lang)["available"]:
            divvun = self._run_divvun(text, canon_lang)
            if not divvun.get("error"):
                return {
                    "available": True,
                    "lang": canon_lang,
                    "engine": "divvun",
                    "findings": [],
                    "divvun": divvun,
                }

        checker = grammar_rules.Checker(canon_lang, lambda word: known.get(word) or outputs(word), self._generator(canon_lang))
        words = [t.word for t in grammar_rules.tokenize(text) if t.kind == "word"]
        result = self.analyze_words(
            list(dict.fromkeys(form for word in words for form in checker.spellings(word))), lang=canon_lang)
        if not result["available"]:
            return result
        if result.get("exit_code", 0):
            return {
                "available": False,
                "lang": canon_lang,
                "error": "grammar_analyzer_failed",
                "detail": result["stderr"],
            }

        def readings(analysis: dict[str, Any]) -> list[str]:
            fields = (line.split("\t") for line in analysis["lines"])
            return [f[1] for f in fields if len(f) >= 3 and f[2] != "+?"]

        known = {word: readings(analysis) for word, analysis in result["results"].items()}

        def outputs(word: str) -> list[str]:
            if word not in known:
                found = self.analyze_words([word], lang=canon_lang).get("results", {}).get(word)
                known[word] = readings(found) if found else []
            return known[word]

        return {
            "available": True,
            "lang": canon_lang,
            "engine": "rules",
            "findings": grammar_rules.findings(checker, text),
            **({"divvun": divvun} if divvun is not None else {}),
        }

    def _generator(self, lang: str) -> Callable[[str], list[str]]:
        """Word forms for the corrections. Without the generator the findings have none."""
        spec = self.commands["generator"]
        if not self._availability_for(spec, lang=lang)["available"]:
            return lambda query: []

        def forms(query: str) -> list[str]:
            _, stdout, _, _ = self._lookup(spec, [query], lang)
            fields = (line.split("\t") for line in stdout.splitlines())
            return [f[1] for f in fields if len(f) >= 3 and f[2] != "+?"]

        return forms

    def availability(self, *, refresh: bool = True, lang: str = "vro") -> dict[str, Any]:
        canon_lang = normalize_giella_lang(lang)
        return {
            key: self._availability_for(spec, lang=canon_lang, refresh=refresh)
            for key, spec in self.commands.items()
        }

    def availability_by_language(self, *, refresh: bool = True) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for lang_code in GIELLA_LANGS:
            caps = GIELLA_CAPABILITIES.get(lang_code, tuple(self.commands.keys()))
            out[lang_code] = {
                key: self._availability_for(self.commands[key], lang=lang_code, refresh=refresh)
                for key in caps
            }
        return out

    def _invalidate_availability(self, name: str, lang: str) -> None:
        with self._availability_lock:
            self._availability_cache.pop((name, lang), None)

    def _env_for_lang(self, lang: str) -> dict[str, str]:
        env = dict(os.environ)
        env["GIELLA_LANG"] = lang
        if self.giella_share_dir is not None:
            env.setdefault("VRO_GIELLA_SHARE_DIR", str(self.giella_share_dir))
        return env

    def _divvun_command(self, lang: str = "vro") -> list[str]:
        if self.commands["grammar"].command:
            return shlex.split(self.commands["grammar"].command)
        return [_binary("divvun-checker") or "divvun-checker", "-a", str(self._model(f"{lang}.zcheck", lang))]

    def _divvun_availability(self, lang: str = "vro") -> dict[str, Any]:
        spec = self.commands["grammar"]
        if spec.command:
            return self._availability_for(spec, lang=f"divvun:{lang}")
        if not _binary("divvun-checker") or not self._model(f"{lang}.zcheck", lang).is_file():
            return self._unavailable(spec, f"divvun-checker or {lang}.zcheck is missing", lang=lang)
        return {"available": True, "lang": lang}

    def _ask_checker(self, text: str, lang: str) -> list[str] | None:
        """Output of the running checker, started when there is no idle one. None when it failed."""
        path = self._model(f"{lang}.zcheck", lang)
        try:
            version = path.stat().st_mtime_ns
            with self._checkers_lock:
                kept_version, checker = self._checkers.pop(lang, (version, None))
            if checker is not None and kept_version != version:  # the file was replaced
                checker.stop()
                checker = None
            if checker is None:
                checker = _Checker(self._divvun_command(lang), self._env_for_lang(lang))
        except OSError:
            return None
        lines = None
        try:
            lines = checker.lines(text)
        finally:
            with self._checkers_lock:
                keep = lines is not None and lang not in self._checkers
                if keep:
                    self._checkers[lang] = (version, checker)
            if not keep:
                checker.stop()
        return lines

    def close(self) -> None:
        """Stop the running checkers."""
        with self._checkers_lock:
            checkers = [checker for _, checker in self._checkers.values()]
            self._checkers.clear()
        for checker in checkers:
            checker.stop()

    def _run_divvun(self, text: str, lang: str = "vro") -> dict[str, Any]:
        if not self.commands["grammar"].command:
            lines = self._ask_checker(text, lang)
            if lines is not None:
                return {"lines": lines}
        # A command of the user's own, or a checker that failed: run it once, which also gives the error.
        try:
            done = subprocess.run(
                self._divvun_command(lang), input=text + "\n", text=True, capture_output=True, timeout=60,
                check=False, env=self._env_for_lang(lang),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"error": f"divvun-checker failed: {type(exc).__name__}", "lines": []}
        if done.returncode:
            return {"error": done.stderr.strip()[:300] or "divvun-checker failed", "lines": []}
        return {"lines": [line for line in done.stdout.splitlines() if line.strip()]}

    def _availability_for(self, spec: CommandSpec, *, lang: str = "vro", refresh: bool = False) -> dict[str, Any]:
        if spec.name == "grammar" and not lang.startswith("divvun"):  # native .zcheck or FST fallback
            divvun = self._divvun_availability(lang)
            if divvun["available"]:
                return {"available": True, "name": "grammar", "lang": lang, "engine": "divvun"}
            return self._availability_for(self.commands["analyzer"], lang=lang, refresh=refresh)
        cache_key = (spec.name, lang)
        if not refresh:
            with self._availability_lock:
                cached = self._availability_cache.get(cache_key)
                if cached is not None:
                    return cached

        result = self._probe_availability(spec, lang=lang)
        with self._availability_lock:
            self._availability_cache[cache_key] = result
        return result

    def _probe_availability(self, spec: CommandSpec, *, lang: str = "vro") -> dict[str, Any]:
        if lang == "divvun":
            lang = "vro"
        elif lang.startswith("divvun:"):
            lang = lang.split(":", 1)[1]
        if not spec.command:
            name = f"{lang}.zhfst" if spec.name == "speller" and _binary("hfst-ospell") else _FST_FILES.get(spec.name, _FST_FILES["analyzer"])
            path = self._model(name, lang)
            if not path.is_file():
                return self._unavailable(spec, f"missing {path}", lang=lang)
            return {"available": True, "name": spec.name, "lang": lang}
        args = shlex.split(spec.command)
        if not args:
            return self._unavailable(spec, "empty command", lang=lang)

        executable = args[0]
        if os.sep in executable:
            path = Path(executable)
            if path.exists() and os.access(path, os.X_OK):
                check = self._run_check(args, env=self._env_for_lang(lang))
                if check is not None and check.returncode != 0:
                    reason = check.stderr.strip() or check.stdout.strip() or f"{spec.name} --check failed"
                    return self._unavailable(spec, reason, lang=lang)
                return {"available": True, "lang": lang, "command": spec.command}
            return self._unavailable(spec, f"{path} is missing or not executable", lang=lang)

        if shutil.which(executable):
            return {"available": True, "lang": lang, "command": spec.command}
        return self._unavailable(spec, f"{executable} was not found on PATH", lang=lang)

    @staticmethod
    def _run_check(args: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str] | None:
        try:
            return subprocess.run(
                [*args, "--check"],
                text=True,
                capture_output=True,
                timeout=5,
                check=False,
                env=env,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None

    @staticmethod
    def _unavailable(spec: CommandSpec, reason: str, *, lang: str = "vro") -> dict[str, Any]:
        return {
            "available": False,
            "name": spec.name,
            "lang": lang,
            "env_var": spec.env_var,
            "reason": reason,
            "setup_hint": spec.setup_hint,
        }
