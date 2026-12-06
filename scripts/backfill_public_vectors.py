#!/usr/bin/env python3
"""Backfill missing 512D int8 Voyage-4-Nano vectors into south_estonian_public.db.

1. Copies exact-text reusable 512D int8 vectors from a private snapshot (read-only).
2. Embeds all remaining unique texts locally with Voyage-4-Nano (document role, 512D int8).
3. Drops and rebuilds the three libSQL vector indexes and verifies DB integrity.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

import libsql
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vro_mcp.public_data import APPLICATION_ID, verify_public_data
from vro_mcp.runners.embeddings import DEFAULT_DIM, VoyageNanoRunner, vector8_json

TABLES = (
    ("dict_definitions", "id", "definition_text", "def_vec", "idx_dict_def_vec"),
    ("corpus_translations", "id", "translated_text", "tr_vec", "idx_translations_vec"),
    ("corpus_units", "id", "text", "orig_vec", "idx_corpus_orig_vec"),
)


def drop_vector_indexes(pub_path: Path) -> None:
    with closing(libsql.connect(str(pub_path))) as con:
        for _, _, _, _, idx_name in TABLES:
            con.execute(f"DROP INDEX IF EXISTS {idx_name}")
        con.commit()


def copy_reusable_vectors(pub_path: Path, priv_path: Path) -> None:
    """Copy exact-text matching vectors from priv_path into pub_path where NULL."""
    t0 = time.time()
    with closing(sqlite3.connect(str(pub_path))) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("ATTACH DATABASE ? AS priv", (str(priv_path.resolve()),))
        for tbl, pk, txt_col, vec_col, _ in TABLES:
            before = con.execute(f"SELECT count(*) FROM main.{tbl} WHERE {vec_col} IS NULL").fetchone()[0]
            if before == 0:
                continue
            print(f"[reuse] {tbl}: building temp text->vec map from private DB...", flush=True)
            con.execute("DROP TABLE IF EXISTS temp._reuse_map")
            con.execute("CREATE TEMP TABLE _reuse_map (txt TEXT PRIMARY KEY, vec BLOB)")
            con.execute(
                f"INSERT OR IGNORE INTO temp._reuse_map (txt, vec) "
                f"SELECT {txt_col}, {vec_col} FROM priv.{tbl} "
                f"WHERE {vec_col} IS NOT NULL AND {txt_col} IS NOT NULL AND {txt_col} != ''"
            )
            con.execute(
                f"UPDATE main.{tbl} "
                f"SET {vec_col} = (SELECT m.vec FROM temp._reuse_map m WHERE m.txt = main.{tbl}.{txt_col}) "
                f"WHERE {vec_col} IS NULL "
                f"AND EXISTS (SELECT 1 FROM temp._reuse_map m WHERE m.txt = main.{tbl}.{txt_col})"
            )
            con.commit()
            after = con.execute(f"SELECT count(*) FROM main.{tbl} WHERE {vec_col} IS NULL").fetchone()[0]
            print(f"[reuse] {tbl}: copied {before - after:,} vectors ({after:,} still missing)", flush=True)
        con.execute("DROP TABLE IF EXISTS temp._reuse_map")
        con.execute("DETACH DATABASE priv")
    print(f"[reuse] Done in {time.time() - t0:.1f}s", flush=True)


def backfill_with_model(pub_path: Path, model_dir: Path, batch_size: int = 128, commit_every: int = 2000) -> None:
    """Embed all remaining NULL rows across all three tables using Voyage-4-Nano."""
    runner = VoyageNanoRunner(model_dir, dim=DEFAULT_DIM, device="auto", batch_size=batch_size)
    # Force model load & print selected device
    runner._ensure_loaded()
    print(f"[embed] Loaded Voyage-4-Nano on device={runner._device}, dim={runner.dim}, batch_size={batch_size}", flush=True)

    # Drop vector indexes before bulk updates so writes are fast and clean
    with closing(libsql.connect(str(pub_path))) as con:
        for _, _, _, _, idx_name in TABLES:
            con.execute(f"DROP INDEX IF EXISTS {idx_name}")
        con.commit()

    with closing(libsql.connect(str(pub_path))) as con:
        for tbl, pk, txt_col, vec_col, _ in TABLES:
            rows = con.execute(
                f"SELECT {pk}, {txt_col} FROM {tbl} WHERE {vec_col} IS NULL ORDER BY {pk}"
            ).fetchall()
            if not rows:
                print(f"[embed] {tbl}: 0 missing, skipping", flush=True)
                continue

            # Deduplicate texts within this table to avoid redundant GPU work
            text_to_ids: dict[str, list[int]] = {}
            for row_id, text in rows:
                t = (text or "").strip()
                if not t:
                    continue
                text_to_ids.setdefault(t, []).append(row_id)

            unique_texts = list(text_to_ids.keys())
            # Sort by length so batches have minimal padding waste on MPS!
            unique_texts.sort(key=len)
            print(
                f"[embed] {tbl}: {len(rows):,} rows -> {len(unique_texts):,} unique texts to embed",
                flush=True,
            )

            t0 = time.time()
            done_texts = 0
            pending_updates: list[tuple[str, int]] = []
            chunk_size = batch_size * 8

            for start in range(0, len(unique_texts), chunk_size):
                chunk = unique_texts[start : start + chunk_size]
                # Truncate very long texts to ~2000 chars for fast, clean embedding
                inputs = [t[:2000] for t in chunk]
                vecs = runner.encode_documents(inputs)
                for text, vec in zip(chunk, vecs):
                    vjson = vector8_json(vec, dim=DEFAULT_DIM)
                    for row_id in text_to_ids[text]:
                        pending_updates.append((vjson, row_id))

                done_texts += len(chunk)
                if len(pending_updates) >= commit_every or done_texts == len(unique_texts):
                    con.executemany(
                        f"UPDATE {tbl} SET {vec_col} = vector8(?) WHERE {pk} = ?",
                        pending_updates,
                    )
                    con.commit()
                    pending_updates.clear()

                elapsed = time.time() - t0
                rate = done_texts / max(elapsed, 1e-6)
                eta = (len(unique_texts) - done_texts) / max(rate, 1e-6)
                if done_texts == len(unique_texts) or (start // chunk_size) % 5 == 0:
                    print(
                        f"[embed] {tbl}: {done_texts:,}/{len(unique_texts):,} "
                        f"({100.0 * done_texts / len(unique_texts):.1f}%) | "
                        f"{rate:.1f} texts/s | ETA {eta / 60:.1f}m",
                        flush=True,
                    )

        print("[index] Rebuilding libSQL vector indexes...", flush=True)
        t_idx = time.time()
        for tbl, _, _, vec_col, idx_name in TABLES:
            t1 = time.time()
            con.execute(
                f"CREATE INDEX {idx_name} ON {tbl}(libsql_vector_idx("
                f"{vec_col}, 'metric=cosine', 'compress_neighbors=float1bit', 'max_neighbors=20'))"
            )
            con.commit()
            print(f"[index] Built {idx_name} in {time.time() - t1:.1f}s", flush=True)
        con.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        con.commit()
        if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Database integrity check failed after vector backfill!")
        print(f"[index] All vector indexes rebuilt in {time.time() - t_idx:.1f}s", flush=True)

    verify_public_data(pub_path)
    print("[done] Public database verified and 100% vectorized!", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data/south_estonian_public.db")
    parser.add_argument("--private-db", type=Path, default=ROOT.parent / "voro-mcp-private/data/south_estonian.db")
    parser.add_argument("--model-dir", type=Path, default=ROOT.parent / "voro-mcp-private/models/voyage_4_nano")
    parser.add_argument("--batch-size", type=int, default=128)
    args = parser.parse_args()

    drop_vector_indexes(args.db)
    if args.private_db and args.private_db.is_file():
        copy_reusable_vectors(args.db, args.private_db)
    backfill_with_model(args.db, args.model_dir, batch_size=args.batch_size)


if __name__ == "__main__":
    main()
