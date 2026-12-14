"""Apply import_smugri4.clean_eki_seto_notation to an already built public database, in place.

The importer now cleans the EKI Seto dictionary on import; this brings an existing database in line
without a full rebuild. The external-content FTS index is updated row by row. Embeddings (orig_vec) are
left as they are, computed from the glued text.

    python scripts/fix_seto_dictionary_notation.py data/south_estonian_public.db [--dry-run]
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_smugri4 import SOURCE_CLEANERS  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("db", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    con = sqlite3.connect(str(args.db))
    changed = 0
    for slug, clean in SOURCE_CLEANERS.items():
        rows = con.execute("SELECT id, text FROM corpus_units WHERE source_slug = ?", (slug,)).fetchall()
        updates = [(clean(text), rid, text) for rid, text in rows if clean(text) != text]
        changed += len(updates)
        print(f"{slug}: {len(updates)} of {len(rows)} units change")
        for new, rid, old in updates[:3]:
            print(f"  {old!r}\n  -> {new!r}")
        if args.dry_run or not updates:
            continue
        with con:
            for new, rid, old in updates:
                con.execute("INSERT INTO corpus_fts(corpus_fts, rowid, text) VALUES ('delete', ?, ?)", (rid, old))
                con.execute("UPDATE corpus_units SET text = ? WHERE id = ?", (new, rid))
                con.execute("INSERT INTO corpus_fts(rowid, text) VALUES (?, ?)", (rid, new))
    if not args.dry_run and changed:
        con.execute("INSERT INTO corpus_fts(corpus_fts) VALUES ('integrity-check')")
        print("FTS integrity check ok")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
