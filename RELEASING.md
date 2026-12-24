# Building and publishing the public dataset

Build from a unified South Estonian snapshot using the reviewed
[source manifest](src/vro_mcp/sources-public.json). The source database is opened
read-only. The build creates a fresh database, adds source attribution, and
rebuilds the full-text and vector indexes, word frequencies, and cognate groups.

```sh
PYTHONPATH=src .venv/bin/python scripts/build_public_data.py /path/to/source.db \
  --wiki-dump /path/to/fiu_vrowiki-pages-articles-multistream.xml \
  --documents /path/to/fiction-metadata.jsonl \
  --documents /path/to/setomaa-metadata.jsonl \
  --publisher-parallel /path/to/paralleelkorpus-master \
  --estonian-ids /path/to/ids_et_dictionary.tsv \
  --website-corpus-root /path/to/website-corpus

python3 src/vro_mcp/public_data.py data/south_estonian_public.db
make test
make package-data
```

Repeat `--wiki-dump` for older snapshots needed to identify pages, in
chronological order, and `--documents` for each source metadata file.
The website corpus root supplies the corpus selections and saved HTML
manifests used to verify page provenance.
For the noncommercial edition, also pass `--smugri-root` pointing to a
checkout of [TartuNLP SMUGRI-4](https://huggingface.co/datasets/tartuNLP/smugri4-data)
at revision `902597137be2310f03f5b33292cb01c7585d639b` and save the official
[CC BY-NC-SA 4.0 legal text](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.txt)
as `data/LICENSE-NC-SA`. Git LFS data can be checked out in place or placed
under `lfs_objects/` beside the checkout, preserving its relative path.
The importer checks the pinned Git blob or LFS object before reading it.

Upload the archive to the
[dataset repository](https://huggingface.co/datasets/south-estonian-nlp/south-estonian-mcp-data)
under `open/` or `research/`, tag the revision, and update `DATA_REVISION` in
`src/vro_mcp/installer.py`. GiellaLT files are released the same way in
[south-estonian-giellalt](https://huggingface.co/south-estonian-nlp/south-estonian-giellalt)
(`GIELLA_REVISION`).

# Publishing the package

The wheel holds the code, grammar guides, leakage rules and the 3.6 MB language
identification model. Data and GPL-licensed GiellaLT files are never packaged;
`south-estonian-mcp setup` downloads them.

```sh
rm -rf dist && uv build && uvx twine check dist/*
uvx twine upload dist/*
```
