"""Standard Estonian morphology via Vabamorf, mapped onto GiellaLT South Estonian tags.

Vabamorf ships inside the `estnltk` wheel. Importing `estnltk` itself pulls in the
whole library (pandas, nltk, matplotlib, ...), so we load only its self-contained
`estnltk.vabamorf` subpackage (stdlib + one C extension + lexicon files). Install
it with `pip install --no-deps estnltk==1.7.5`.
"""
from __future__ import annotations

import importlib.util
import sys
import threading
import types
from typing import Any

_lock = threading.Lock()
_vabamorf: Any = None
_load_error: str | None = None

# Vabamorf case codes -> GiellaLT case tags.
_CASES = {
    "n": "Nom", "g": "Gen", "p": "Par", "ill": "Ill", "adt": "Ill", "in": "Ine", "el": "Ela",
    "all": "All", "ad": "Ade", "abl": "Abl", "tr": "Tra", "ter": "Ter", "es": "Ess",
    "ab": "Abe", "kom": "Com",
}
# Vabamorf verb form codes -> GiellaLT tag suffixes (alternatives where Vabamorf is ambiguous).
_VERB_FORMS: dict[str, tuple[str, ...]] = {
    "n": ("Act+Ind+Prs+Sg1",), "d": ("Act+Ind+Prs+Sg2",), "b": ("Act+Ind+Prs+Sg3",),
    "me": ("Act+Ind+Prs+Pl1",), "te": ("Act+Ind+Prs+Pl2",), "vad": ("Act+Ind+Prs+Pl3",),
    "sin": ("Act+Ind+Prt+Sg1",), "sid": ("Act+Ind+Prt+Sg2", "Act+Ind+Prt+Pl3"),
    "s": ("Act+Ind+Prt+Sg3",), "sime": ("Act+Ind+Prt+Pl1",), "site": ("Act+Ind+Prt+Pl2",),
    "ksin": ("Act+Cond+Prs+Sg1",), "ksid": ("Act+Cond+Prs+Sg2", "Act+Cond+Prs+Pl3"),
    "ks": ("Act+Cond+Prs+Sg3",), "ksime": ("Act+Cond+Prs+Pl1",), "ksite": ("Act+Cond+Prs+Pl2",),
    "o": ("Act+Imprt+Sg2", "Act+Ind+ConNeg"), "neg o": ("Act+Ind+ConNeg",), "neg": ("Act+Ind+ConNeg",),
    "ge": ("Act+Imprt+Pl2",), "da": ("Inf",), "ma": ("Inf/mA", "Ma"),
    "nud": ("Act+PrfPrc",), "tud": ("Pss+PrfPrc",), "takse": ("Pss+Ind+Prs",), "ti": ("Pss+Ind+Prt",),
}
# Proper nouns (H) are tried both as GiellaLT +Prop and as plain nouns (Võro "Võro" is +N).
_NOMINAL_POS: dict[str, tuple[str, ...]] = {"S": ("N",), "A": ("A",), "H": ("N+Prop", "N")}


def _load() -> Any:
    global _vabamorf, _load_error
    if _vabamorf is not None or _load_error is not None:
        return _vabamorf
    with _lock:
        if _vabamorf is not None or _load_error is not None:
            return _vabamorf
        try:
            if "estnltk" not in sys.modules:
                spec = importlib.util.find_spec("estnltk")
                if spec is None or not spec.submodule_search_locations:
                    raise ImportError("estnltk is not installed (pip install --no-deps estnltk==1.7.5)")
                # Namespace stub: lets us import estnltk.vabamorf without running estnltk/__init__.py.
                stub = types.ModuleType("estnltk")
                stub.__path__ = list(spec.submodule_search_locations)
                sys.modules["estnltk"] = stub
            from estnltk.vabamorf.morf import Vabamorf

            _vabamorf = Vabamorf()
        except Exception as exc:  # missing wheel, broken extension, missing lexicon
            _load_error = f"{type(exc).__name__}: {exc}"
    return _vabamorf


def availability() -> dict[str, Any]:
    if _load() is not None:
        return {"available": True}
    return {"available": False, "error": _load_error, "hint": "pip install --no-deps estnltk==1.7.5"}


def analyze(word: str) -> list[dict[str, str]]:
    """Unique Vabamorf readings (lemma, pos, form) of one Estonian word, without guessing."""
    vm = _load()
    if vm is None:
        return []
    result = vm.analyze([word], disambiguate=False, guess=False, propername=False)
    readings: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in result[0]["analysis"] if result else []:
        key = (item["lemma"], item["partofspeech"], item["form"].strip())
        if key not in seen:
            seen.add(key)
            readings.append({"lemma": key[0], "pos": key[1], "form": key[2]})
    return readings


def giella_tags(pos: str, form: str) -> list[str]:
    """GiellaLT tag suffixes (after `lemma+`) for one Vabamorf reading; [] when unsupported."""
    if pos in _NOMINAL_POS:
        parts = form.split()
        if len(parts) == 1 and parts[0] == "adt":
            parts = ["sg", "adt"]
        if len(parts) != 2 or parts[0] not in ("sg", "pl") or parts[1] not in _CASES:
            return []
        number = "Sg" if parts[0] == "sg" else "Pl"
        return [f"{prefix}+{number}+{_CASES[parts[1]]}" for prefix in _NOMINAL_POS[pos]]
    if pos == "V":
        return [f"V+{suffix}" for suffix in _VERB_FORMS.get(form, ())]
    return []
