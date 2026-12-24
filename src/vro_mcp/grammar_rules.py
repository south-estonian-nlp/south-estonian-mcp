"""Rule-based grammar checker for Võro, Seto and Mulgi.

A port of south-estonian-proofing/grammar (also used in the browser on kiil.tech). Change the
rules there first, then here; tests/test_grammar_rules.py holds the shared example sentences.
A rule stays silent when the analyser does not know a word, or when any reading of it fits.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

Lookup = Callable[[str], Iterable[str]]


def _ranges(kinds: str) -> str:
    """A regex character class body for the Unicode categories that start with one of `kinds`."""
    out, start, last = [], None, -2
    for code in range(0x32000):
        if unicodedata.category(chr(code))[0] not in kinds:
            continue
        if code != last + 1:
            if start is not None:
                out.append((start, last))
            start = code
        last = code
    out.append((start, last))
    return "".join(f"\\U{a:08x}-\\U{b:08x}" for a, b in out)


# JavaScript's \s, which differs slightly from Python's.
_S = "\\t\\n\\v\\f\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"
_L, _LM, _N = _ranges("L"), _ranges("LM"), _ranges("N")
_TOKEN = re.compile(
    rf"https?://[^{_S}]+|www\.[^{_S}]+|[^{_S}@]+@[^{_S}@]+"
    rf"|(?:[{_LM}]\.)+(?=[{_S}{_L}]|\Z)"
    rf"|[{_LM}]+(?:[-'’´ʼ][{_LM}]+)*['’´ʼ]?"
    rf"|[0-9]+(?:[.,:][0-9]+)*|[^{_S}{_L}{_N}]"
)
_GAP = re.compile("[ \t\u00a0]+")
_CAMEL = re.compile("[a-zäöüõšž][A-ZÄÖÜÕŠŽ]")
_CLASSES = ("V", "N", "A", "Num", "Pron", "Det", "Adv", "Adp", "Po", "Pr", "CC", "CS", "Interj", "Pcle", "ABBR", "ACR")
_CASES = ("Nom", "Gen", "Par", "Ill", "Ine", "Ela", "All", "Ade", "Abl", "Tra", "Ter", "Ess", "Abe", "Com")
_PERSONS = ("Sg1", "Sg2", "Sg3", "Pl1", "Pl2", "Pl3")
_NOISE = re.compile(r"(?:Err|Use|Dial|Sem|Cmp|Hom\d|v\d|Prop→A|Multi|Der$|Temp)")


def _upper(char: str) -> bool:
    return unicodedata.category(char) == "Lu"


def fold(word: str) -> str:
    """All apostrophes become one letter. In Seto they mark a sound, so they are never dropped."""
    return re.sub("['´ʼ′`]", "’", unicodedata.normalize("NFC", word).lower()).replace("\U000107a5", "q")


def _words(text: str) -> frozenset[str]:
    return frozenset(fold(word) for word in text.split())


@dataclass(eq=False)
class Reading:
    output: str
    lemma: str = ""
    pos: str | None = None
    tags: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        parts = self.output.split("#")
        self.compound = len(parts) > 1
        self.lemma, *rest = parts[-1].split("+")
        tags = [tag for tag in rest if tag and not _NOISE.match(tag)]
        self.tags = has = frozenset(tags)
        self.pos = next((tag for tag in reversed(tags) if tag in _CLASSES), None)
        self.proper = "Prop" in has
        self.number = "Pl" if "Pl" in has else "Sg" if "Sg" in has else None
        self.case = next((case for case in _CASES if case in has), None)
        self.person = next((person for person in _PERSONS if person in has), None)
        verb = self.pos == "V"
        self.neg = bool(has & {"ConNeg", "ConNegII", "Neg"})
        finite = verb and "Ind" in has and not self.neg and not has & {"Pss", "Impers", "Pass"}
        self.present = finite and "Prs" in has and self.person is not None
        self.past = finite and "Prt" in has and self.person is not None
        self.ma_inf = verb and bool(has & {"Inf/mA", "Ma"}) and not self.case
        self.da_inf = verb and "Inf" in has and "Ma" not in has and not self.case
        # The generator wants the reading without the marks that say how standard a form is.
        self.clean = re.sub(r"\+(?:Err|Use|Dial)(?:/[^+#]+)?", "", self.output)

    @property
    def verb_stem(self) -> str:
        return self.clean[: self.clean.rfind("+V+") + 2]

    @property
    def noun_stem(self) -> str | None:
        hits = list(re.finditer(r"\+(?:Sg|Pl)(?=\+)", self.clean))
        return self.clean[: hits[-1].start()] if hits else None


@dataclass(eq=False)
class Token:
    raw: str
    start: int
    gap: str
    checker: "Checker | None" = field(default=None, repr=False)
    first: bool = False

    def __post_init__(self) -> None:
        self.end = self.start + len(self.raw)
        self.word = unicodedata.normalize("NFC", self.raw)
        self.low = fold(self.word)
        self.capital = _upper(self.word[0])
        raw = self.raw
        letter = unicodedata.category(raw[0])[0] == "L"
        if re.match(r"(?:https?:|www\.)", raw, re.I) or "@" in raw:
            self.kind = "skip"
        elif re.fullmatch(rf"(?:[{_LM}]\.)+", raw):
            self.kind = "abbr"
        else:
            self.kind = "word" if letter else "number" if raw[0] in "0123456789" else "punct"

    @cached_property
    def readings(self) -> list[Reading]:
        return self.checker.read(self.word) if self.kind == "word" and self.checker else []


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    end = 0
    for match in _TOKEN.finditer(text):
        token = Token(match[0], match.start(), text[end:match.start()])
        before = tokens[-1] if tokens else None
        # A sentence starts at the beginning, after a line break, and after closing punctuation.
        token.first = (
            before is None or "\n" in token.gap
            or before.kind == "punct" and before.raw in set(".!?…:\"“”„«»()–—-")
        )
        end = token.end
        tokens.append(token)
    return tokens


def _glottal_style(tokens: list[Token]) -> str:
    """Which mark the writer uses for the final glottal stop: "q", an apostrophe, or none."""
    words = [t for t in tokens if t.kind == "word" and len(t.word) > 1]
    q = sum(t.word[-1] in "qQ" for t in words)
    mark = sum(t.low[-1] == "’" and t.word[-1] not in "qQ" for t in words)
    return "q" if q > mark else "’" if mark else ""


def _match_case(source: str, target: str) -> str:
    letters = [c for c in source if c.isalpha()]
    if len(letters) > 1 and all(c == c.upper() != c.lower() for c in letters):
        return target.upper()
    return target[0].upper() + target[1:] if _upper(source[0]) else target


def _with_style(form: str, style: str) -> str:
    if form and form[-1] in "qQ’'´":
        return form[:-1] + (style or ("´" if form[-1] == "´" else ""))
    return form


@dataclass(eq=False)
class Hit:
    rule: str
    start: int
    end: int
    suggestions: list[str]
    a: str = ""
    b: str = ""


def _all(t: Token | None, test: Callable[[Reading], Any]) -> bool:
    return t is not None and bool(t.readings) and all(test(r) for r in t.readings)


def _some(t: Token | None, test: Callable[[Reading], Any]) -> bool:
    return t is not None and any(test(r) for r in t.readings)


def _is_word(t: Token | None) -> bool:
    return t is not None and t.kind == "word"


def _near(a: Token | None, b: Token | None) -> bool:
    """Neighbours in the same clause: nothing but spaces between them."""
    return a is not None and b is not None and bool(_GAP.fullmatch(b.gap))


def _inner(t: Token) -> bool:
    return t.capital and not t.first  # a capital inside a sentence is probably a name


# Left out because they are also other words: tii (road), mii (our), and Mulgi sia (pigs).
_PRONOUNS = {
    lang: {person: _words(words) for person, words in table.items()}
    for lang, table in {
        "vro": {"Sg1": "ma maq mina", "Sg2": "sa saq sina", "Sg3": "tä tää", "Pl1": "mi miq miiq",
                "Pl2": "ti tiq tiiq", "Pl3": "nä nääq nimäq nemäq"},
        "seto": {"Sg1": "ma mina", "Sg2": "sa sina", "Sg3": "tä", "Pl1": "mi", "Pl2": "ti", "Pl3": "nä nimä nimä’ nä’"},
        "mulgi": {"Sg1": "ma mia mina", "Sg2": "sa sina", "Sg3": "ta temä", "Pl1": "me", "Pl2": "te",
                  "Pl3": "na nemä nemäd nevä"},
    }.items()
}
# Verb persons a source accepts with each pronoun. Short plural forms are the preferred style in Võro.
_ACCEPTED = {"Sg1": ["Sg1"], "Sg2": ["Sg2"], "Sg3": ["Sg3"], "Pl1": ["Pl1", "Sg1"], "Pl2": ["Pl2", "Sg2"], "Pl3": ["Pl3"]}
_ADVERBS = _words(
    "iks õks õkva kah ka jo ju viil viel vil nüüd nüid no noʼ sis sõs siss esi õnnõ ennegi inne enne tõtõst väega "
    "väegaq õigõ periselt küll külh kül muidoki muduki iki ütski hoobis joba joba’ alasi alati")
# Endings that show the person beyond doubt. A final -s is also the short conditional, which has no
# person, and endingless forms can be a gap in the lexicon, so neither is used as evidence.
_VRO_CLEAR = {"Sg2": r"t$", "Sg3": r"^(om|um)$|[td]$", "Pl1": r"mi[q’]?$", "Pl3": r"^(om|um)ma|v[aä][q’]?$"}
_CLEAR = {"vro": _VRO_CLEAR, "seto": _VRO_CLEAR,
          "mulgi": {"Sg2": r"t$", "Sg3": r"^om$|p$", "Pl1": r"me$", "Pl3": r"^om$|ve$"}}
_LINKERS = _words("ja ni nink ning vai või ega ei")
_NEGATORS = {"vro": _words("ei eiq es esq"), "seto": _words("ei õi es õs ei’ õi’"), "mulgi": _words("ei es")}
_NUMERALS = {
    "vro": _words("kats katś kolm koĺm neli nelli kuus kuuś säidse katõsa katõssa ütesä ütessä kümme viis viiś mitu mito"),
    "seto": _words("kats katś kolm kol’ neli nelli kuus kuuś säidse katõsa ütesä kümme viis viiś mitu mito"),
    "mulgi": _words("kats katś kolm neli viis kuus säitse säidse katessa kateksa ütessä üteksä kümme mitu"),
}
# Verbs whose dependent verb is the ma-infinitive, and verbs that take the da-infinitive.
_GOVERN_MA = re.compile(
    "^(pidämä|pidäme|peatame|nakkama|naksma|nagama|nakkame|akkama|akkame|minemä|mineme|kutsma|harima|juhtuma|johtuma|trehvämä)$")
_GOVERN_DA = re.compile(
    "^(võima|võidma|võime|tahtma|tahtme|mõistma|mõistme|toht́?ma|tohtme|julgõma|julgema|märkmä|lubama|lubame|andma|anme"
    "|miildümä|avitama|aviteme|pallõma|plaanitama|püüdmä)$")
# The ma-infinitive has its own tag in each lexicon. pyhfst does not reject tags a lexicon lacks.
_MA_TAG = {"vro": "Inf/mA", "seto": "Inf+Ma", "mulgi": "Ma"}
_MUST = re.compile("^(pidämä|pidäme|piätämä|pidama)$")
_MOTION = re.compile(
    "^(minemä|mineme|tulõma|tuleme|jäämä|jääme|nakkama|naardma|nakkame|akkama|akkame|käümä|käimä|kävvüme|saatma|saama"
    "|saame|opatama|panõma|paneme|kutsma|tougama)$")
_RELATIVE = {"vro": _words("kiä kes miä mis kon koh kost"), "seto": _words("kiä kiä’ kes miä miä’ mia mia’ mis koh kost"),
             "mulgi": _words("kes mis kos kellel kelle")}
_ASKING = re.compile(
    "^(sama|samma|kiä|kes|miä|mia|mis|mink|minka|minkä|määne|mäände|mäntse|mitu|mito|kas|ku|kui|kuis|kon|koh|kos|ei|es|õi"
    "|õs|egä|ega|või|vai)")
_DOUBLED = _words("ja et õt om omma ommaq omma’ oll olli ku aga vai pääl jaos man kes kiä miä mis kon koh ma mi es õs üts")
# Common verbs whose bare form is safe to read as a verb.
_PLAIN = re.compile(
    "^(minemä|mineme|tulõma|tuleme|tegemä|tegeme|süümä|sööme|süüme|juuma|juume|võtma|võtme|andma|anme|nägemä|nägeme|kaema"
    "|ostma|ostme|elämä|eläme|kirotama|kirjuteme|kõnõlõma|kõneleme|lugõma|lugeme|magama|magame)$")
_COLLECTIVE = re.compile(
    "^(rahvas|pere|perre|paar|hulk|jago|jagu|osa|inämbüs|inäbüs|kari|parv|kamp|rühm|tosin|puul|pool|kogo|seto|suguvõsa)")
_NOT_BEFORE_ET = _words(
    "selle selleq nii nii’ ni niq ja a aga ah või vai kui ku nink ning tuuperäst tuuperast selleperäst seoperäst ilma nõnda "
    "ninda õks iks kae no vaivalt vaivolt pallald pallalt õnnõ juhul mitte peris sis sys seost tuust tõttu ent sest samal "
    "nigu ega esiki isiki ka kah kooni koni kuni muud muuk tuu tuud toda sedä sii sellest seeperast põhjusel asemel samahn "
    "arvatõn hoolimalda siski hot hoḱ just õkva näet vot ütski mis miä mia umbõs muidoki rohkõmb pigemb inämb niivõrd "
    "nikani perrä perrast enne inne jaos vaeva vaevu võiolla võibolla või-olla võib-olla olla olla’ ollaq arvada arvada’ "
    "arvadaq olkõgi olkõki olgugi olgugi’ olku olku’ ainult pia sedäsi sedäviisi sedaviisi niimuudu nimuudu õnnõgi kos vaid "
    "mil ütesõnaga piaaigu piaaegu olkõ olkõq olkõ’ asõmõl asemel või-ollaq võiollaq jah aituma aitümä aiq olõ-õi olõ-i "
    "või-olla’ et õt tollõ tuuperrä siiperäst siiperast olguki vaat nõda’ nõda sõs")


class Checker:
    """`lookup` and `generate` take a string and return analyser or generator outputs."""

    def __init__(self, lang: str, lookup: Lookup, generate: Lookup) -> None:
        self.lang, self._lookup, self._generate = lang, lookup, generate
        self._cache: dict[str, list[Reading]] = {}

    def spellings(self, word: str) -> list[str]:
        """Spelling systems differ in how they write the glottal stop, so every likely one is tried."""
        low = fold(word)
        out = [low]
        if "’" in low:
            out += [low.replace("’", "´"), low.replace("’", "'")]
        if low.endswith("’"):
            out.append(low[:-1] + "q")
        if low.endswith("q") and self.lang != "vro":
            out.append(low[:-1] + "’")
        return out

    def read(self, word: str) -> list[Reading]:
        if word not in self._cache:
            outputs = dict.fromkeys(o for form in self.spellings(word) for o in self._lookup(form))
            if not outputs and any(map(_upper, word)):
                outputs = dict.fromkeys(self._lookup(word))
            found = [Reading(o) for o in outputs]
            # An accidental compound split says little when the lexicon also lists the word whole.
            self._cache[word] = [r for r in found if not r.compound] or found
        return self._cache[word]

    def make(self, *queries: str) -> list[str]:
        forms = (f for q in queries for f in self._generate(q) if f and "(" not in f)
        return list(dict.fromkeys(re.sub("['′]", "’", unicodedata.normalize("NFC", f)) for f in forms))

    def styled(self, t: Token, forms: Iterable[str]) -> list[str]:
        return [_match_case(t.word, _with_style(f, self.style)) for f in forms]

    def verb_forms(self, t: Token, *tags: str, only: Callable[[Reading], Any] = lambda r: True) -> list[str]:
        return self.styled(t, [f for r in t.readings if only(r) for f in self.make(*(f"{r.verb_stem}+{x}" for x in tags))])

    def noun_forms(self, t: Token, tags: str) -> list[str]:
        return self.styled(t, [f for r in t.readings if r.noun_stem for f in self.make(f"{r.noun_stem}+{tags}")])

    def check(self, text: str) -> list[Hit]:
        self.text, self.t = text, tokenize(text)
        for token in self.t:
            token.checker = self
        self.style = _glottal_style(self.t)
        found: list[Hit] = []
        for name, rule in RULES.items():
            if name in ONLY and self.lang not in ONLY[name]:
                continue
            for i in range(len(self.t)):
                if hit := rule(self, i):
                    hit.rule = name
                    hit.suggestions = [s for s in dict.fromkeys(hit.suggestions) if s != text[hit.start:hit.end]][:4]
                    found.append(hit)
        found.sort(key=lambda h: (h.start, h.end))
        # Two rules can point at the same words. The first one listed is kept.
        return [h for i, h in enumerate(found) if not any(o.start < h.end and h.start < o.end for o in found[:i])]

    # Helpers that look around token i.
    def at(self, i: int) -> Token | None:
        return self.t[i] if 0 <= i < len(self.t) else None

    def low(self, i: int) -> str:
        token = self.at(i)
        return token.low if token else ""

    def pair(self, i: int) -> tuple[Token, Token] | None:
        a, b = self.t[i], self.at(i + 1)
        return (a, b) if b is not None and _near(a, b) else None

    def clause(self, i: int) -> list[Token]:
        """Any other verb in the same clause can be what the marked form belongs to."""
        a = b = i
        while a > 0 and self.t[a].gap and self.t[a - 1].kind != "punct":
            a -= 1
        while b + 1 < len(self.t) and self.t[b + 1].kind != "punct":
            b += 1
        return self.t[a:b + 1]

    def domain(self, i: int) -> bool:
        """".om" and ".ma" are internet domains."""
        before = self.at(i - 1)
        return before is not None and before.raw == "." and not self.t[i].gap

    def is_clear(self, t: Token) -> bool:
        table = _CLEAR[self.lang]
        return _all(t, lambda r: r.person in table and re.search(table[r.person], t.low))


def _must(r: Reading) -> bool:
    return bool(_MUST.match(r.lemma))


def _hit(a: Token, b: Token, suggestions: list[str], first: Token, second: Token | None = None) -> Hit:
    return Hit("", a.start, b.end, suggestions, first.raw, second.raw if second else "")


def _noun_only(t: Token, test: Callable[[Reading], Any]) -> bool:
    return (_is_word(t) and not _inner(t) and not _CAMEL.search(t.raw)
            and _all(t, lambda r: r.pos == "N" and not r.proper and test(r)))


def _nom(number: str) -> Callable[[Reading], bool]:
    return lambda r: r.number == number and r.case == "Nom"


def _adposition(t: Token | None) -> bool:
    return _some(t, lambda r: r.pos in ("Po", "Adp", "Pr"))


def _finite(t: Token) -> bool:
    return _all(t, lambda r: r.pos == "V" and not r.da_inf and not r.ma_inf) and _some(t, lambda r: r.present or r.past)


def _other_verb(c: Checker, i: int, a: Token, b: Token) -> bool:
    return any(
        x is not a and x is not b and (
            re.match("nakat|naada|arvada", x.low)
            or _some(x, lambda r: r.da_inf or r.ma_inf or r.pos == "V" and (_MOTION.match(r.lemma) or _must(r))))
        for x in c.clause(i))


def _two_finite_verbs(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if not _is_word(b) or b.capital or re.match("(taha|om|um|näet|opit|tii$)", b.low):
        return None
    # "taha" is also "behind", so it counts only right after "I".
    if re.fullmatch("taha[’q]?", a.low):
        if c.low(i - 1) not in _PRONOUNS[c.lang]["Sg1"]:
            return None
    elif not _all(a, lambda r: r.pos == "V" and (r.present or r.past) and (
            _GOVERN_DA.match(r.lemma) and r.lemma[0] in "vtm" and not r.lemma.startswith("miil") or _must(r))):
        return None
    # "lää" is also a negative form and an imperative. Without a negator neither fits here.
    clause = c.clause(i)
    if any(x.low in _NEGATORS[c.lang] or re.search("[-–](i|ei|õi|es|õs|s|ui|ai)$", x.low) for x in clause):
        return None
    # "lää" and "tulõ" are also nouns (mud, fire). An infinitive later on means "want" belongs to that.
    common = (_some(b, lambda r: r.present and _PLAIN.match(r.lemma)) and not _adposition(c.at(i + 2))
              and not any(_some(x, lambda r: r.da_inf or r.ma_inf) for x in clause))
    if not _all(b, lambda r: r.present or common and (_PLAIN.match(r.lemma) or r.pos == "N")):
        return None
    tag = _MA_TAG[c.lang] if _some(a, _must) else "Inf"
    return _hit(b, b, c.verb_forms(b, tag, only=lambda r: r.present), a, b)


def _one_plural(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    after = c.at(i + 2)
    if (not re.fullmatch("üts|üits|egä|mõni", a.low) or not _noun_only(b, _nom("Pl")) or b.low[-1] not in "q’"
            or _near(b, after) and _adposition(after)):
        return None
    return _hit(b, b, c.noun_forms(b, "Sg+Nom"), a, b)


def _without_case(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    before = c.low(i - 1)
    if (a.low != "ilma" or not _noun_only(b, lambda r: r.case == "Com") or before == "ilmast"
            or re.match("kaia|kae|vaade|vaada", before) or any(_some(x, lambda r: r.case == "Abe") for x in c.clause(i))):
        return None
    return _hit(b, b, c.noun_forms(b, f"{b.readings[0].number}+Abe"), a, b)


def _postposition_case(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if not re.fullmatch("jaos|jaost|jaoss|kotsilõ|kotsile|kaudu", b.low) or not _noun_only(a, _nom("Sg")):
        return None
    forms = c.noun_forms(a, "Sg+Gen")
    return _hit(a, a, forms, a, b) if forms else None


def _superlative(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if not re.fullmatch("kõgõ|kõigõ|kige|kõˆkõ", a.low) or not _is_word(b) or not _all(b, lambda r: (
            r.pos == "A" and r.case == "Nom" and not r.tags & {"Comp", "Superl"}
            and not re.search("m[aä]ne$|^viim|^vaht|^üte|^alom|^võimalik$|mine$", r.lemma))):
        return None
    forms = [f for r in b.readings for f in c.make(r.clean.replace("+A+", "+A+Comp+", 1))]
    return _hit(b, b, c.styled(b, forms), a, b)


def _noun_verb_number(c: Checker, i: int) -> Hit | None:
    if c.lang == "mulgi" or not (pair := c.pair(i)):
        return None
    a, b = pair
    after = c.at(i + 2)
    if (not (a.first or re.fullmatch(",|et|õt|ku|a|aga|kas", c.low(i - 1))) or not _is_word(b)
            or _COLLECTIVE.match(a.low) or after is None or not _near(b, after)):
        return None
    if (not _noun_only(a, _nom("Pl")) or a.low.startswith("mõlõ") or re.search("(n[uü]|[td][uü]?)[q’]?$", after.low)
            or after.low.startswith("väl")
            or any(x is not b and _some(x, lambda r: r.pos == "V") for x in c.clause(i))):
        return None
    if not _all(b, lambda r: r.present and r.person == "Sg3" and r.lemma in ("olõma", "olema")):
        return None
    return _hit(b, b, c.verb_forms(b, "Act+Ind+Prs+Pl3"), a, b)


def _after_verb(c: Checker, i: int) -> bool:
    """ "saa ei läts": here the negator belongs to the verb before it."""
    before = c.at(i - 1)
    return before is not None and _near(before, c.t[i]) and (
        not before.readings or _some(before, lambda r: r.pos == "V"))


def _negation_infinitive(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    negators = _NEGATORS[c.lang]
    if a.low not in negators or b.capital or not _is_word(b) or not _all(b, lambda r: r.ma_inf) or c.domain(i):
        return None
    # A list of things not done, whose verb came earlier in the clause.
    if any(x is not a and x.low in negators for x in c.clause(i)) or _after_verb(c, i):
        return None
    return _hit(b, b, c.verb_forms(b, "Act+Ind+ConNeg", "Act+Ind+Prs+ConNeg"), a, b)


def _agreement_inverted(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    person = next((p for p in ("Sg1", "Sg2") if b.low in _PRONOUNS[c.lang][p]), None)
    if (person is None or b.capital or not _is_word(a) or _inner(a) or c.domain(i)
            or not _all(a, lambda r: r.present and r.person != person and not _must(r)) or not c.is_clear(a)):
        return None
    if re.fullmatch("ja|ni|nink|ning", c.low(i + 2)) or any(
            x is not a and _some(x, lambda r: r.present or r.past or r.neg) for x in c.clause(i)):
        return None
    return _hit(a, a, c.verb_forms(a, f"Act+Ind+Prs+{person}"), b, a)


def _participle_ending(c: Checker, i: int) -> Hit | None:
    t = c.t[i]
    if not _is_word(t) or t.capital or not re.search("(nu|nü|tu|tü)d$", t.low) or t.readings:
        return None
    around = [x for x in c.t[max(0, i - 5):i + 6] if x is not t and _is_word(x)]
    if len(around) < 3 or sum(bool(x.readings) for x in around) < len(around) * 0.8:
        return None
    form = t.low[:-1] + ("" if c.lang == "mulgi" else "q")
    if not any(r.pos in ("V", "A") for r in c.read(form)):
        return None
    return _hit(t, t, c.styled(t, [form]), t)


def _comma_but(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if b.word not in ("a", "kuna") or not _is_word(a) or _inner(a) or a.first or not re.search("[.,!?]", c.text):
        return None
    clause = c.clause(i)
    k = next(n for n, x in enumerate(clause) if x is b)
    after = c.at(i + 2)
    if (not any(map(_finite, clause[:k])) or not any(map(_finite, clause[k + 1:])) or not _near(b, after)
            or after.low in ("ja", "ni", "nink") or len(a.word) < 3 or a.low in ("nink", "ning", "vai")):
        return None
    return _hit(a, b, [f"{a.raw}, {b.raw}"], a, b)


def _sentence_capital(c: Checker, i: int) -> Hit | None:
    t, p, w = c.t[i], c.at(i - 1), c.at(i - 2)
    if (not _is_word(t) or t.capital or p is None or p.raw != "." or t.gap != " " or p.gap or _CAMEL.search(t.raw)
            or not _is_word(w) or len(w.word) < 4 or len(t.word) < 2 or not w.readings or not t.readings):
        return None
    if not _upper(c.text.strip()[0]):
        return None
    return _hit(t, t, [t.word[0].upper() + t.word[1:]], t)


def _agreement(c: Checker, i: int) -> Hit | None:
    p = c.t[i]
    if not _is_word(p):
        return None
    person = next((x for x in _PERSONS if p.low in _PRONOUNS[c.lang][x]), None)
    v = c.at(i + 1)

    def loud(t: Token | None) -> bool:
        return t is not None and len(t.word) > 1 and t.word == t.word.upper()

    # "MA" among small letters is an abbreviation.
    if person is None or loud(p) and not loud(v) or c.domain(i):
        return None
    # Only where a clause clearly starts. Elsewhere "nä" can be an object and "ma" part of a longer subject.
    before = c.at(i - 1)
    if not p.first and not (before and re.fullmatch(",|;|et|õt|ku|kui|a|aga|kas|selle|sis|sõs|ja|ni|nink|ning", before.low)):
        return None
    if not _near(p, v):
        return None
    if v.low in _ADVERBS and _near(v, c.at(i + 2)):
        v = c.at(i + 2)
    if not _is_word(v) or v.capital and not loud(v):
        return None
    ok = _ACCEPTED[person]
    if not _all(v, lambda r: r.present and r.person not in ok and not _must(r)) or not c.is_clear(v):
        return None
    # In Mulgi "ta tääd", "ta kaot" are third-person forms without an ending.
    if c.lang == "mulgi" and person == "Sg3":
        return None
    if before and _near(before, p):
        # "ma and you go": a joined subject takes a plural verb.
        if before.low in _LINKERS and _some(v, lambda r: r.person.startswith("Pl")):
            return None
        # "olõt sa": the pronoun already follows a verb that agrees with it.
        if _some(before, lambda r: (r.present or r.past) and r.person in ok):
            return None
    # "mi" and "ti" are also "our" and "your". Another verb in the clause means they may be.
    if person in ("Pl1", "Pl2") and any(x is not v and _some(x, lambda r: r.present or r.past) for x in c.clause(i)):
        return None
    return _hit(v, v, c.verb_forms(v, f"Act+Ind+Prs+{ok[0]}"), p, v)


def _negation_form(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if a.low not in _NEGATORS[c.lang] or not _is_word(b) or b.capital:
        return None
    # Plural forms after "ei" are living usage in Tartu, Mulgi and northern Võro.
    if not _all(b, lambda r: (r.present or r.past) and (r.person.startswith("Sg") or b.low in ("om", "um"))):
        return None
    if not c.is_clear(b) or c.domain(i) or _after_verb(c, i):
        return None
    return _hit(b, b, c.verb_forms(b, "Act+Ind+ConNeg", "Act+Ind+Prs+ConNeg"), a, b)


def _numeral_case(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    after = c.at(i + 2)
    if a.low not in _NUMERALS[c.lang] or not _is_word(b) or _inner(b):
        return None
    if not a.low.startswith("mit") and c.lang != "mulgi" and not _some(a, lambda r: r.pos in ("Num", "N")):
        return None
    if re.search("^(kõrd|küländ|põlv|tuhat|sada|mill?jon|pääle)|st$", b.low) or after and after.raw == "-":
        return None
    if not _all(b, lambda r: r.pos == "N" and r.case == "Nom" and not r.proper):
        return None
    if _near(b, after) and _is_word(after) and (
            not after.readings or _some(after, lambda r: r.pos in ("N", "A") and r.case == "Par")):
        return None
    return _hit(b, b, c.noun_forms(b, "Sg+Par"), a, b)


def _infinitive_da(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if (b.capital or b.low == "teedä" or not _is_word(b) or not _all(b, lambda r: r.ma_inf)
            or not _all(a, lambda r: r.pos == "V" and not r.ma_inf and not r.da_inf and _GOVERN_DA.match(r.lemma))
            or _other_verb(c, i, a, b)):
        return None
    return _hit(b, b, c.verb_forms(b, "Inf"), a, b)


def _infinitive_ma(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if (b.capital or b.low == "teedä" or b.low.startswith("arvada") or not _is_word(b) or not _all(b, lambda r: r.da_inf)
            or not _all(a, lambda r: r.pos == "V" and not r.ma_inf and not r.da_inf
                        and (_GOVERN_MA.match(r.lemma) or r.lemma == "piätämä")
                        and not (_must(r) and "PrfPrc" in r.tags))
            or _other_verb(c, i, a, b)):
        return None
    return _hit(b, b, c.verb_forms(b, _MA_TAG[c.lang]), a, b)


def _infinitive_need(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if (a.low not in ("vaia", "vaja", "tarvis") or not _is_word(b) or not _all(b, lambda r: r.ma_inf)
            or _other_verb(c, i, a, b)):
        return None
    return _hit(b, b, c.verb_forms(b, "Inf"), a, b)


def _attribute_comitative(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if not _is_word(a) or not _is_word(b) or b.capital or _inner(a) or b.low.startswith("jumal"):
        return None
    for case in ("Com", "Abe"):
        if (_all(a, lambda r: r.pos == "A" and r.case == case and r.number == "Sg")
                and _all(b, lambda r: r.pos == "N" and r.case == case and r.number == "Sg" and not r.proper)):
            return _hit(a, a, c.noun_forms(a, "Sg+Gen"), a, b)
    return None


def _comma_et(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if not _is_word(a) or b.word not in ("et", "õt") or a.low in _NOT_BEFORE_ET or a.first and len(a.word) < 4:
        return None
    # Only after a verb: after other words "et" is too often part of a fixed phrase.
    # Nouns that can be read as verbs, and "to be", gave too many wrong marks.
    if not _all(a, lambda r: r.pos == "V") or re.fullmatch("om|um|omma|ommaq|omma’|ommava’", a.low):
        return None
    # Verse and notes without any punctuation follow their own habits.
    after = c.at(i + 2)
    if not re.search("[.,!?]", c.text) or after and after.capital and _inner(a):
        return None
    return _hit(a, b, [f"{a.raw}, {b.raw}"], a, b)


def _comma_relative(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if (b.low not in _RELATIVE[c.lang] or b.capital or not _is_word(a) or _inner(a) or a.first
            or not re.search("[.,!?]", c.text) or not _all(a, lambda r: r.pos == "N" and not r.proper)):
        return None
    # Both halves need a verb of their own, and the first must not be a question or a comparison.
    whole = c.clause(i)
    k = next(n for n, x in enumerate(whole) if x is b)

    def verb(x: Token) -> bool:
        return _all(x, lambda r: r.pos == "V") and _some(x, lambda r: r.present or r.past or r.neg)

    if any(_ASKING.match(x.low) for x in whole[:k]) or not any(map(verb, whole[:k])) or not any(map(verb, whole[k + 1:])):
        return None
    return _hit(a, b, [f"{a.raw}, {b.raw}"], a, b)


def _comma_selle_et(c: Checker, i: int) -> Hit | None:
    s, a, e = c.t[i], c.at(i - 1), c.at(i + 1)
    if (s.word not in ("selle", "tuuperäst", "tuuperast", "selleperäst") or e is None or e.word not in ("et", "õt")
            or not _near(a, s) or not _near(s, e) or not _is_word(a) or len(a.word) < 4 or not a.readings
            or not re.search("[.,!?]", c.text) or _some(a, lambda r: r.pos in ("CC", "CS", "Adv", "Pcle"))):
        return None
    return _hit(a, s, [f"{a.raw}, {s.raw}"], a, s)


def _repeated_word(c: Checker, i: int) -> Hit | None:
    if not (pair := c.pair(i)):
        return None
    a, b = pair
    if (not _is_word(a) or not _is_word(b) or a.low != b.low or a.low not in _DOUBLED
            or b.capital and (not a.first or a.word == a.word.upper())):
        return None
    if c.low(i + 2) == a.low or c.low(i - 1) == a.low or c.domain(i):
        return None
    # "Om om." is an emphatic answer.
    if a.first and re.match("om|oll|olli", a.low):
        return None
    return _hit(a, b, [a.raw], a, b)


def _space_before_mark(c: Checker, i: int) -> Hit | None:
    t, a = c.t[i], c.at(i - 1)
    if t.raw not in (",", "!", "?", ".") or not _GAP.fullmatch(t.gap) or not _is_word(a):
        return None
    if re.match(f"[^{_S}]", c.text[t.end:t.end + 1]):
        return None
    return Hit("", a.end, t.end, [t.raw], t.raw)


def _space_after_comma(c: Checker, i: int) -> Hit | None:
    t, a, b = c.t[i], c.at(i - 1), c.at(i + 1)
    if t.raw != "," or t.gap or not _is_word(a) or not _is_word(b) or b.gap or len(a.word) < 2 or len(b.word) < 2:
        return None
    return _hit(t, b, [f"{t.raw} {b.raw}"], t)


def _space_after_stop(c: Checker, i: int) -> Hit | None:
    t, a, b = c.t[i], c.at(i - 1), c.at(i + 1)
    if (t.raw not in (".", "!", "?") or t.gap or not _is_word(a) or not _is_word(b) or b.gap or len(a.word) < 3
            or not b.capital or a.word == a.word.upper() or len(b.word) < 2
            or unicodedata.category(b.word[1]) != "Ll" or not a.readings or not b.readings):
        return None
    return _hit(t, b, [f"{t.raw} {b.raw}"], t)


def _double_mark(c: Checker, i: int) -> Hit | None:
    t, b, after = c.t[i], c.at(i + 1), c.at(i + 2)
    if b is None or "\n" in b.gap or t.raw != "," or b.raw not in (",", ".", ";"):
        return None
    if t.gap or not _is_word(c.at(i - 1)) or re.match(f"[^{_S}]", c.text[b.end:b.end + 1]) or after and after.raw == b.raw:
        return None
    return Hit("", t.start, b.end, [b.raw], t.raw + b.raw)


def _extra_space(c: Checker, i: int) -> Hit | None:
    t, a = c.t[i], c.at(i - 1)
    if not re.fullmatch("[ \u00a0]{2,}", t.gap) or not _is_word(a) or not _is_word(t):
        return None
    return Hit("", a.end, t.start, [" "])


# The order decides which rule is kept when two mark the same words.
RULES: dict[str, Callable[[Checker, int], Hit | None]] = {
    "two-finite-verbs": _two_finite_verbs,
    "one-plural": _one_plural,
    "without-case": _without_case,
    "postposition-case": _postposition_case,
    "superlative": _superlative,
    "noun-verb-number": _noun_verb_number,
    "negation-infinitive": _negation_infinitive,
    "agreement-inverted": _agreement_inverted,
    "participle-ending": _participle_ending,
    "comma-but": _comma_but,
    "sentence-capital": _sentence_capital,
    "agreement": _agreement,
    "negation-form": _negation_form,
    "numeral-case": _numeral_case,
    "infinitive-da": _infinitive_da,
    "infinitive-ma": _infinitive_ma,
    "infinitive-need": _infinitive_need,
    "attribute-comitative": _attribute_comitative,
    "comma-et": _comma_et,
    "comma-relative": _comma_relative,
    "comma-selle-et": _comma_selle_et,
    "repeated-word": _repeated_word,
    "space-before-mark": _space_before_mark,
    "space-after-comma": _space_after_comma,
    "space-after-stop": _space_after_stop,
    "double-mark": _double_mark,
    "extra-space": _extra_space,
}
ONLY = {"one-plural": ("vro", "seto")}
_TYPING = {"repeated-word", "space-before-mark", "space-after-comma", "space-after-stop", "extra-space"}
# At least five marks read in published text, about nine in ten right. No speaker has judged the others.
PROVEN = {"vro": {"comma-et", "comma-selle-et", *_TYPING}, "seto": {"comma-et", *_TYPING}, "mulgi": {"comma-et", *_TYPING}}

_MESSAGES = {
    "two-finite-verbs": "After “{a}” use an infinitive, not the personal form “{b}”.",
    "one-plural": "After “{a}” the noun is singular, not “{b}”.",
    "without-case": "After “ilma” (without) the noun takes the “without” case, not “{b}”.",
    "postposition-case": "Before “{b}” the noun is in the genitive, not “{a}”.",
    "superlative": "For “most”, “{a}” is followed by the comparative, not “{b}”.",
    "noun-verb-number": "“{a}” is plural, so the verb is plural too, not “{b}”.",
    "negation-infinitive": "“{a}” is not followed by the ma-infinitive “{b}”.",
    "agreement-inverted": "“{b}” does not agree with “{a}” in person.",
    "participle-ending": "“{a}” has the Estonian ending.",
    "comma-but": "There is usually a comma before “{b}”.",
    "sentence-capital": "A sentence starts with a capital letter: “{a}”.",
    "agreement": "“{b}” does not agree with “{a}” in person.",
    "negation-form": "After “{a}” the verb has no personal ending, so not “{b}”.",
    "numeral-case": "After “{a}” the noun is in the partitive, not “{b}”.",
    "infinitive-da": "“{a}” takes the da-infinitive, not “{b}”.",
    "infinitive-ma": "“{a}” takes the ma-infinitive, not “{b}”.",
    "infinitive-need": "After “{a}” use the da-infinitive, not “{b}”.",
    "attribute-comitative": "Before “{b}” the adjective stays in the genitive, not “{a}”.",
    "comma-et": "There is usually a comma before “{b}”.",
    "comma-relative": "There is usually a comma before a clause that starts with “{b}”.",
    "comma-selle-et": "There is usually a comma before the reason: “, {b} …”.",
    "repeated-word": "“{a}” is written twice in a row.",
    "space-before-mark": "There is no space before “{a}”.",
    "space-after-comma": "Put a space after “{a}”.",
    "space-after-stop": "Put a space after “{a}” at the end of a sentence.",
    "double-mark": "Two punctuation marks stand next to each other.",
    "extra-space": "There is an extra space between the words.",
}
REASONS = {
    "two-finite-verbs": "The verb for can, want or must already carries the person, so the next verb is an infinitive.",
    "one-plural": "The words for one, every and some speak of one at a time, so the noun is singular.",
    "without-case": "“Ilma” means without, and published text almost always uses the “without” case after it, not the “with” case.",
    "postposition-case": "These postpositions join to the noun through its genitive form.",
    "superlative": "The superlative is made of kõgõ or kige and the comparative form.",
    "noun-verb-number": "A plural subject takes a plural verb.",
    "negation-infinitive": "A negator is followed by the verb’s negative form. An infinitive needs another verb before it.",
    "agreement-inverted": "The verb agrees with the pronoun even when the pronoun comes after it.",
    "participle-ending": "The South Estonian participle does not have the final -d of Estonian.",
    "comma-but": "The comma separates two clauses that each have their own verb.",
    "sentence-capital": "The capital shows where a new sentence starts.",
    "agreement": "The verb ending shows who acts, so I, you, he/she and they each need their own form.",
    "negation-form": "In a negative sentence the verb does not show the person: after ei and es one form serves everyone.",
    "numeral-case": "After two and up, and after “how many”, the counted noun is in the partitive singular.",
    "infinitive-da": "Verbs for can, want, know how and allow almost always take the da-infinitive in published text.",
    "infinitive-ma": "Verbs for must, begin and go almost always take the ma-infinitive in published text.",
    "infinitive-need": "The word for “needed” mostly takes the da-infinitive in published text.",
    "attribute-comitative": "In the “with” and “without” cases only the noun takes the ending. The adjective stays in the genitive.",
    "comma-et": "The comma shows where the dependent clause begins.",
    "comma-relative": "The comma shows that a clause describing the noun follows.",
    "comma-selle-et": "The comma separates the reason from the rest of the sentence.",
    "repeated-word": "The same small word twice in a row is usually a typing slip.",
    "space-before-mark": "A punctuation mark belongs to the word before it.",
    "space-after-comma": "The space after a comma keeps the words apart.",
    "space-after-stop": "The space separates a finished sentence from the next.",
    "double-mark": "A comma does not stand next to another punctuation mark.",
    "extra-space": "Words are separated by one space.",
}


def findings(checker: Checker, text: str) -> list[dict[str, Any]]:
    """Marks for a text. Spans count UTF-16 units, as Divvun and JavaScript do."""
    out = []
    for hit in checker.check(text):
        start, end = (len(text[:at].encode("utf-16-le", "surrogatepass")) // 2 for at in (hit.start, hit.end))
        out.append({
            "word": text[hit.start:hit.end], "span": [start, end], "code": hit.rule, "suggestions": hit.suggestions,
            "message": _MESSAGES[hit.rule].format(a=hit.a, b=hit.b),
        })
    return out
