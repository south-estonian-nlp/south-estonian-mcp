"""Exact vector search over the 8-bit vectors stored in the South Estonian database.

DiskANN walks a graph and misses most of the true nearest neighbours in this data.
Here every vector is compared with the query, so nothing can be skipped. Each table
is loaded on first use and stays in its 8-bit form (520 bytes per 512-dim vector).

Reading vectors out of a multi-gigabyte database is slow on network storage. Run
`python -m vro_mcp.exact_vectors DATABASE` to write them to compact files next to it;
they are ignored when they do not belong to the database being served.
"""
from __future__ import annotations

import hashlib
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

# table -> (vector column, columns that searches filter on, integer link column)
TABLES: dict[str, tuple[str, tuple[str, ...], str | None]] = {
    "dict_definitions": ("def_vec", ("lang", "target_lang"), None),
    "corpus_units": ("orig_vec", ("lang", "source_slug", "unit_level"), None),
    "corpus_translations": ("tr_vec", ("lang", "target_lang", "origin"), "unit_rowid"),
}
_CHUNK = 8192
_TRAILER = 11  # alpha (f32), shift (f32), padding, leftover count, type tag


def vector_file(db_path: Path, table: str) -> Path:
    return db_path.with_name(f"{db_path.stem}.{table}.vectors.npz")


def fingerprint(db_path: Path) -> str:
    """Identify a database by its size, header and evenly spaced samples, not by its date."""
    size = db_path.stat().st_size
    digest = hashlib.sha256(str(size).encode())
    with db_path.open("rb") as handle:
        for i in range(64):
            handle.seek(size * i // 64)
            digest.update(handle.read(4096))
    return digest.hexdigest()


@dataclass
class VectorTable:
    ids: np.ndarray
    data: np.ndarray  # (rows, dim) uint8
    scale: np.ndarray  # alpha / |v|
    offset: np.ndarray  # shift / |v|
    codes: dict[str, np.ndarray]
    names: dict[str, list[str]]
    links: np.ndarray | None = None

    @property
    def nbytes(self) -> int:
        arrays = [self.ids, self.data, self.scale, self.offset, *self.codes.values()]
        return sum(a.nbytes for a in arrays) + (self.links.nbytes if self.links is not None else 0)

    def mask(self, column: str, values: list[str]) -> np.ndarray:
        wanted = [i for i, name in enumerate(self.names[column]) if name in values]
        return np.isin(self.codes[column], wanted)

    def similarities(self, query: np.ndarray) -> np.ndarray:
        query = np.asarray(query, dtype=np.float32)
        query = query / max(float(np.linalg.norm(query)), 1e-12)
        dots = np.empty(len(self.ids), dtype=np.float32)
        try:
            import torch
        except ImportError:
            for start in range(0, len(dots), _CHUNK):
                dots[start : start + _CHUNK] = self.data[start : start + _CHUNK].astype(np.float32) @ query
        else:
            data, vector = torch.from_numpy(self.data), torch.from_numpy(query)
            with torch.inference_mode():
                for start in range(0, len(dots), _CHUNK):
                    dots[start : start + _CHUNK] = (data[start : start + _CHUNK].float() @ vector).numpy()
        return dots * self.scale + self.offset * float(query.sum())

    def top(self, query: np.ndarray, count: int, mask: np.ndarray | None = None) -> list[tuple[int, float]]:
        """Best `count` rows as (id, cosine distance); equal scores are ordered by id."""
        scores = self.similarities(query)
        rows = np.arange(len(scores)) if mask is None else np.flatnonzero(mask)
        if not len(rows) or count < 1:
            return []
        picked = scores[rows]
        if len(rows) > count:
            limit = np.partition(picked, len(picked) - count)[len(picked) - count]
            keep = picked >= limit
            rows, picked = rows[keep], picked[keep]
        order = np.lexsort((self.ids[rows], -picked))[:count]
        return [(int(self.ids[rows[i]]), 1.0 - float(picked[i])) for i in order]


def read_table(conn: Any, table: str) -> VectorTable:
    """Read one table's vectors and filter columns straight from the database."""
    column, filters, link = TABLES[table]
    where = f"FROM {table} NOT INDEXED WHERE {column} IS NOT NULL"
    total, low, high = conn.execute(f"SELECT COUNT(*), MIN(length({column})), MAX(length({column})) {where}").fetchone()
    dim = (low or 0) - _TRAILER
    if not total or low != high or dim < 4 or dim % 4:
        raise ValueError(f"{table}.{column} does not hold uniform 8-bit vectors")
    ids = np.empty(total, np.int64)
    data = np.empty((total, dim), np.uint8)
    scale, offset = np.empty(total, np.float32), np.empty(total, np.float32)
    links = np.empty(total, np.int64) if link else None
    codes = {name: np.empty(total, np.int16) for name in filters}
    seen: dict[str, dict[str, int]] = {name: {} for name in filters}
    selected = ", ".join(["id", column, *filters, *([link] if link else [])])
    cursor = conn.execute(f"SELECT {selected} {where}")
    done = 0
    while rows := cursor.fetchmany(_CHUNK):
        part = slice(done, done + len(rows))
        raw = np.frombuffer(b"".join(row[1] for row in rows), np.uint8).reshape(len(rows), low)
        if (raw[:, -1] != 4).any():
            raise ValueError(f"{table}.{column} does not hold 8-bit vectors")
        factors = raw[:, dim : dim + 8].copy().view("<f4").astype(np.float64)
        alpha, shift = factors[:, 0], factors[:, 1]
        whole = raw[:, :dim].astype(np.int64)
        square = alpha**2 * (whole**2).sum(1) + 2 * alpha * shift * whole.sum(1) + dim * shift**2
        norm = np.sqrt(np.maximum(square, 1e-24))
        ids[part] = [row[0] for row in rows]
        data[part] = raw[:, :dim]
        scale[part], offset[part] = alpha / norm, shift / norm
        for i, name in enumerate(filters):
            known = seen[name]
            codes[name][part] = [known.setdefault(str(row[2 + i] or ""), len(known)) for row in rows]
        if links is not None:
            links[part] = [row[-1] for row in rows]
        done += len(rows)
    if done != total:
        raise ValueError(f"{table} changed while its vectors were being read")
    return VectorTable(ids, data, scale, offset, codes, {k: list(v) for k, v in seen.items()}, links)


def save_table(table: VectorTable, path: Path, mark: str) -> None:
    arrays: dict[str, Any] = {"mark": np.array(mark), "ids": table.ids, "data": table.data,
                              "scale": table.scale, "offset": table.offset}
    for name, values in table.codes.items():
        arrays[f"codes_{name}"] = values
        arrays[f"names_{name}"] = np.array(table.names[name], dtype=np.str_)
    if table.links is not None:
        arrays["links"] = table.links
    partial = path.with_name(path.name + ".partial")
    with partial.open("wb") as handle:
        np.savez(handle, **arrays)
    os.replace(partial, path)


def load_file(path: Path, table: str, mark: str) -> VectorTable | None:
    """Load a prepared file, or None when it is missing or belongs to another database."""
    if not path.exists():
        return None
    filters = TABLES[table][1]
    with np.load(path, allow_pickle=False) as saved:
        if str(saved["mark"]) != mark:
            return None
        return VectorTable(
            saved["ids"], saved["data"], saved["scale"], saved["offset"],
            {name: saved[f"codes_{name}"] for name in filters},
            {name: saved[f"names_{name}"].tolist() for name in filters},
            saved["links"] if "links" in saved.files else None,
        )


class ExactVectors:
    """Loads each table once per database version and answers exact top-k searches."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._signature: Any = None
        self._tables: dict[str, VectorTable | None] = {}

    def table(self, conn: Any, name: str, signature: Any) -> VectorTable | None:
        """The loaded table, or None when it cannot be searched exactly."""
        with self._lock:
            if signature != self._signature:
                self._tables, self._signature = {}, signature
            if name not in self._tables:
                try:
                    path = vector_file(self.db_path, name)
                    loaded = load_file(path, name, fingerprint(self.db_path)) if path.exists() else None
                    self._tables[name] = loaded or read_table(conn, name)
                except Exception as exc:
                    print(f"Exact search is off for {name}, using its DiskANN index: {exc}", file=sys.stderr)
                    self._tables[name] = None
            return self._tables[name]

    def loaded_bytes(self) -> int:
        return sum(t.nbytes for t in self._tables.values() if t is not None)


def main(argv: list[str] | None = None, connect: Callable[[str], Any] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        raise SystemExit("Usage: python -m vro_mcp.exact_vectors DATABASE")
    db_path = Path(args[0]).expanduser()
    if not db_path.is_file():
        raise SystemExit(f"Database not found: {db_path}")
    if connect is None:
        try:
            import libsql

            connect = libsql.connect
        except ImportError:
            import sqlite3

            connect = sqlite3.connect
    conn = connect(str(db_path))
    mark = fingerprint(db_path)
    for name in TABLES:
        table = read_table(conn, name)
        path = vector_file(db_path, name)
        save_table(table, path, mark)
        print(f"{path.name}: {len(table.ids):,} vectors, {path.stat().st_size / 1e6:,.0f} MB")


if __name__ == "__main__":
    main()
