"""Read-only loader for the public South Estonian WordNet (LE-WordNet WN-LMF XML)."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

WordNetRelation = Literal["antonym", "hypernym", "hyponym"]
_RELATION_TYPES: dict[str, tuple[str, ...]] = {
    "antonym": ("antonym",),
    "hypernym": ("hypernym", "instance_hypernym"),
    "hyponym": ("hyponym", "instance_hyponym"),
}
_DC_SOURCE = "{http://purl.org/dc/elements/1.1/}source"


def _lemma_keys(lemma: str) -> set[str]:
    base = unicodedata.normalize("NFC", lemma.strip().casefold())
    base = base.replace("’", "'").replace("ʼ", "'").replace("`", "'")
    out = {base}
    if base.endswith("q"):
        out.add(base[:-1] + "'")
        out.add(base[:-1])
    elif base.endswith("'"):
        out.add(base[:-1] + "q")
        out.add(base[:-1])
    return {k for k in out if k}


@dataclass(frozen=True, slots=True)
class _SynsetRecord:
    base_id: str
    lang: str
    pos: str
    ili: str
    estwn_id: str
    lemmas: tuple[str, ...]
    definitions: dict[str, str]
    relations: tuple[tuple[str, str], ...]  # (rel_type, target_base_id)


_INDEX_VERSION = 1
_INDEX_SCHEMA = """
CREATE TABLE synsets (lang TEXT, id TEXT, pos TEXT, ili TEXT, estwn_id TEXT, lemmas TEXT, definitions TEXT,
                      relations TEXT, PRIMARY KEY (lang, id)) WITHOUT ROWID;
CREATE TABLE lemma_keys (lang TEXT, key TEXT, id TEXT, PRIMARY KEY (lang, key, id)) WITHOUT ROWID;
CREATE TABLE meta (signature TEXT);
"""


class SouthEstonianWordNet:
    """Read-only access to `lewn-public.xml` (WN-LMF 1.0).

    Parsing the 100 MB file takes seconds and a lot of memory, so the first use
    turns it into a small SQLite index beside the file (or in the user's cache
    folder when that location is read-only).
    """

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._index: Path | None = None

    def available(self) -> bool:
        return self.path is not None and self.path.is_file()

    def _signature(self) -> str:
        assert self.path is not None
        stat = self.path.stat()
        return f"{_INDEX_VERSION}:{stat.st_size}:{stat.st_mtime_ns}"

    def _is_current(self, index: Path) -> bool:
        if not index.is_file():
            return False
        try:
            with closing(sqlite3.connect(f"{index.resolve().as_uri()}?mode=ro", uri=True)) as conn:
                return conn.execute("SELECT signature FROM meta").fetchone() == (self._signature(),)
        except sqlite3.Error:
            return False

    def ensure_index(self) -> Path:
        if self._index is not None:
            return self._index
        with self._lock:
            if self._index is not None:
                return self._index
            if not self.available():
                raise FileNotFoundError(f"South Estonian WordNet XML not found: {self.path}")
            assert self.path is not None
            name = self.path.stem + ".index.sqlite"
            places = [self.path.with_name(name), Path.home() / ".cache" / "south-estonian-mcp" / name]
            index = next((place for place in places if self._is_current(place)), None)
            if index is None:
                index = next(place for place in places if self._writable(place.parent))
                self._build(index)
            self._index = index
            return index

    @staticmethod
    def _writable(folder: Path) -> bool:
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False
        return os.access(folder, os.W_OK)

    def _build(self, index: Path) -> None:
        handle, name = tempfile.mkstemp(dir=index.parent, prefix=index.name)
        os.close(handle)
        try:
            with closing(sqlite3.connect(name)) as conn:
                conn.executescript(_INDEX_SCHEMA)
                for rec in self._parse():
                    conn.execute(
                        "INSERT OR REPLACE INTO synsets VALUES (?,?,?,?,?,?,?,?)",
                        (rec.lang, rec.base_id, rec.pos, rec.ili, rec.estwn_id, json.dumps(rec.lemmas),
                         json.dumps(rec.definitions), json.dumps(rec.relations)),
                    )
                    conn.executemany(
                        "INSERT OR IGNORE INTO lemma_keys VALUES (?,?,?)",
                        [(rec.lang, key, rec.base_id) for lemma in rec.lemmas for key in _lemma_keys(lemma)],
                    )
                conn.execute("CREATE INDEX synsets_by_id ON synsets (id)")
                conn.execute("INSERT INTO meta VALUES (?)", (self._signature(),))
                conn.commit()
            os.chmod(name, 0o644)
            os.replace(name, index)
        finally:
            Path(name).unlink(missing_ok=True)

    def _parse(self) -> Iterator[_SynsetRecord]:
        """Stream the synsets of every lexicon without holding the whole document."""
        lang, prefix = "", "-"
        lemmas_by_syn: dict[str, list[str]] = defaultdict(list)
        root: ET.Element | None = None
        for event, element in ET.iterparse(str(self.path), events=("start", "end")):
            if event == "start":
                if element.tag == "Lexicon":
                    lang = element.attrib.get("language", "").strip()
                    prefix = f"{lang}-"
                    lemmas_by_syn = defaultdict(list)
                    root = element
                continue
            if element.tag == "LexicalEntry":
                lemma = element.find("Lemma")
                written = (lemma.attrib.get("writtenForm") or "").strip() if lemma is not None else ""
                for sense in element.findall("Sense") if written else ():
                    base_id = sense.attrib.get("synset", "").removeprefix(prefix)
                    if base_id and written not in lemmas_by_syn[base_id]:
                        lemmas_by_syn[base_id].append(written)
            elif element.tag == "Synset":
                base_id = element.attrib.get("id", "").removeprefix(prefix)
                definitions: dict[str, str] = {}
                for item in element.findall("Definition"):
                    text = (item.text or "").strip()
                    if text and item.attrib.get("language"):
                        definitions.setdefault(item.attrib["language"], text)
                if lang and base_id:
                    yield _SynsetRecord(
                        base_id=base_id,
                        lang=lang,
                        pos=element.attrib.get("partOfSpeech", ""),
                        ili=element.attrib.get("ili", ""),
                        estwn_id=element.attrib.get(_DC_SOURCE, ""),
                        lemmas=tuple(sorted(lemmas_by_syn.get(base_id, ()))),
                        definitions=definitions,
                        relations=tuple(
                            (r.attrib["relType"], r.attrib["target"].removeprefix(prefix))
                            for r in element.findall("SynsetRelation")
                            if r.attrib.get("relType") and r.attrib.get("target")
                        ),
                    )
            else:
                continue
            if root is not None:
                root.clear()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(f"{self.ensure_index().resolve().as_uri()}?mode=ro", uri=True)

    @staticmethod
    def _get(conn: sqlite3.Connection, lang: str, base_id: str) -> _SynsetRecord | None:
        row = conn.execute(
            "SELECT pos, ili, estwn_id, lemmas, definitions, relations FROM synsets WHERE lang = ? AND id = ?",
            (lang, base_id),
        ).fetchone()
        if row is None:
            return None
        return _SynsetRecord(
            base_id, lang, row[0], row[1], row[2], tuple(json.loads(row[3])), json.loads(row[4]),
            tuple((kind, target) for kind, target in json.loads(row[5])),
        )

    @staticmethod
    def _find(conn: sqlite3.Connection, word: str, lang: str) -> list[str]:
        """Synsets of a word; senses shared by more varieties come first, as these are the core meanings."""
        keys = sorted(_lemma_keys(word))
        marks = ",".join("?" for _ in keys)
        return [row[0] for row in conn.execute(
            f"""SELECT k.id, (SELECT count(*) FROM synsets t WHERE t.id = k.id AND t.lemmas <> '[]') AS varieties
                FROM lemma_keys k JOIN synsets s ON s.lang = k.lang AND s.id = k.id
                WHERE k.lang = ? AND k.key IN ({marks})
                GROUP BY k.id ORDER BY varieties DESC, length(s.lemmas), k.id""",
            (lang, *keys),
        )]

    def equivalents(self, word: str, lang: str) -> list[dict[str, Any]]:
        """Senses of a word that other varieties also express, with the words of every variety."""
        with closing(self._connect()) as conn:
            out = []
            for base_id in self._find(conn, word, lang):
                rows = conn.execute("SELECT lang, lemmas, definitions FROM synsets WHERE id = ?", (base_id,)).fetchall()
                by_lang = {row[0]: json.loads(row[1]) for row in rows if row[1] != "[]"}
                if by_lang.keys() - {lang}:
                    definitions = next((json.loads(row[2]) for row in rows if row[0] == lang), {})
                    out.append({"synset_id": base_id, "definitions": definitions, "words": by_lang})
            return out

    @staticmethod
    def _format_synset(conn: sqlite3.Connection, rec: _SynsetRecord, *, exclude_keys: set[str] | None = None) -> dict[str, Any]:
        other_varieties = {
            olang: json.loads(olemmas)
            for olang, olemmas in conn.execute(
                "SELECT lang, lemmas FROM synsets WHERE id = ? AND lang <> ? AND lemmas <> '[]' ORDER BY lang",
                (rec.base_id, rec.lang),
            )
        }
        item: dict[str, Any] = {
            "synset_id": rec.base_id,
            "pos": rec.pos,
            "lemmas": list(rec.lemmas),
            "definitions": dict(rec.definitions),
        }
        if rec.ili:
            item["ili"] = rec.ili
        if rec.estwn_id and rec.estwn_id != rec.base_id:
            item["estwn_id"] = rec.estwn_id
        if exclude_keys is not None:
            item["synonyms"] = [
                lem for lem in rec.lemmas if not (_lemma_keys(lem) & exclude_keys)
            ]
        if other_varieties:
            item["other_varieties"] = other_varieties
        return item

    def lookup(
        self,
        word: str,
        lang: str,
        pos: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        word = word.strip()
        if not word:
            return {"error": "invalid_parameter", "detail": "Provide a non-empty lemma."}
        limit = max(1, min(limit, 50))
        keys = _lemma_keys(word)
        with closing(self._connect()) as conn:
            records = [self._get(conn, lang, base_id) for base_id in self._find(conn, word, lang)]
            matches = [rec for rec in records if rec is not None and (not pos or rec.pos == pos)]
            senses = [self._format_synset(conn, rec, exclude_keys=keys) for rec in matches[:limit]]

        return {
            "word": word,
            "lang": lang,
            "total": len(matches),
            "warning": "Experimental data; verify important forms with lookup_words.",
            "senses": senses,
        }

    def relations(
        self,
        synset_id: str,
        lang: str,
        relation: WordNetRelation | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        synset_id = synset_id.strip()
        if not synset_id:
            return {"error": "invalid_parameter", "detail": "Provide a non-empty synset_id."}
        limit = max(1, min(limit, 50))
        with closing(self._connect()) as conn:
            rec = self._get(conn, lang, synset_id.removeprefix(f"{lang}-"))
            if rec is None:
                return {"error": "not_found", "detail": f"Synset {synset_id!r} not found for variety {lang!r}."}
            grouped: dict[str, list[dict[str, Any]]] = {}
            for group in (relation,) if relation else _RELATION_TYPES:
                targets = dict.fromkeys(target for kind, target in rec.relations if kind in _RELATION_TYPES[group])
                found = [target_rec for target in targets if (target_rec := self._get(conn, lang, target))]
                grouped[group] = [self._format_synset(conn, item) for item in found[:limit]]
            synset = self._format_synset(conn, rec)

        return {
            "synset": synset,
            "lang": lang,
            "warning": "Experimental data; verify important forms with lookup_words.",
            "relations": grouped,
        }
