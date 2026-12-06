# South Estonian MCP

An MCP server giving AI assistants (Claude, Codex, Cursor, and any MCP client) dictionary lookup, attested corpus search, parallel translations, grammar references, and proofing tools for **Võro, Seto, Mulgi, Tartu, Leivu, Lutsi, and Kraasna**.

> **Pre-1.0:** Tools and versioned dataset releases (`data-v6-nc`, `giella-v1`) are actively improved over time. Pin `VRO_DATA_TAG` if you need a fixed snapshot.

## What you can ask your AI

Once connected, you can ask things like:

- *"How do you say 'forest' or 'tomorrow' in Võro, Seto, and Mulgi, and show me real corpus examples?"*
- *"Check this Võro paragraph for Estonian influence, copula agreement, and spelling."*
- *"Inflect the Võro noun `kiil` across singular and plural cases, and check the grammar guide for negation."*

## Quick start (local, zero API keys or GPU needed)

Requires **Python 3.11+**. The base install works completely offline with no API keys or GPU (full-text search across 95k dictionary entries, 278k corpus units, 87k parallel pairs, grammar guides, and leakage rules).

```sh
git clone https://github.com/south-estonian-nlp/south-estonian-mcp.git
cd south-estonian-mcp
make install
make data
.venv/bin/south-estonian-mcp-check
```

### Connect your MCP client

- **Claude Code:**
  ```sh
  claude mcp add south-estonian -- "$PWD/.venv/bin/south-estonian-mcp"
  ```
- **Codex CLI:**
  ```sh
  codex mcp add south-estonian -- "$PWD/.venv/bin/south-estonian-mcp"
  ```
- **Claude Desktop / Cursor / generic JSON config:**
  Run `make local-url` to print the ready-to-paste `mcpServers` JSON snippet for your checkout path.

On Debian or Ubuntu, `make setup` also installs the optional GiellaLT binaries and downloads the Võro runtime bundle (`giella-v1`). See [DEPLOY.md](DEPLOY.md) to host it remotely on Modal (scales to zero on Modal's free tier) and [RELEASING.md](RELEASING.md) for dataset builds.

## Coverage by variety

| Variety | Dictionary | Corpus | Parallel | Grammar guides & rules | GiellaLT (optional) |
| --- | :---: | :---: | :---: | :---: | :---: |
| **Võro (`vro`)** | Yes | Yes | Yes | Yes | Yes (`giella-v1`) |
| **Seto (`seto`)** | Yes | Yes | Yes | Yes | Bring your own |
| **Mulgi (`mulgi`)** | Yes | Yes | Yes | Yes | Bring your own |
| **Tartu (`tartu`)** | Yes | Word freq | — | Yes | — |
| **Leivu / Lutsi / Kraasna** | Yes | Word freq | — | Yes | — |

## Tools

| Task | Tools |
| --- | --- |
| Find a form or meaning | `lookup_words`, `search_dictionary_semantic`, `find_cognates`, `lookup_south_estonian_wordnet`, `get_south_estonian_wordnet_relations` |
| Find real usage or human translations | `search_corpus`, `get_word_usage_examples`, `search_parallel_examples`, `word_exists_in_bag` |
| Review a draft | `lint_text`, `check_purity_with_rules`, `find_unknown_words`, `find_unrecognized_words`, `count_text` |
| Analyze and generate forms *(optional GiellaLT)* | `analyze_word`, `generate_forms`, `generate_paradigm`, `suggest_correction` |
| Check spelling and grammar *(optional GiellaLT)* | `spellcheck`, `grammar_check` |
| Translate and classify | `translate_mt`, `classify_language` |
| Read references or inspect setup | `get_grammar_resource`, `get_language_stats`, `check_setup` |

`translate_mt` uses TartuNLP Neurotõlge for supported Võro API directions, with optional local models for offline translation and Seto transfer.

## Optional add-ons (not required for base use)

- **GiellaLT morphology & proofing (optional):** Enables `analyze_word`, `generate_forms`, `generate_paradigm`, `spellcheck`, and `grammar_check` for Võro via `make giella` (fetches `giella-v1`, GPL-3.0). Set `VRO_GIELLA_SHARE_DIR` to point to a custom bundle (including Seto/Mulgi when available).
- **Semantic vector search (optional):** Full-text search works out of the box. For hybrid/vector search, install the `semantic` extra and download the Apache-2.0 Voyage-4-Nano checkpoint:
  ```sh
  .venv/bin/pip install -e '.[semantic]'
  .venv/bin/hf download voyageai/voyage-4-nano \
    --revision 433ece5e27a1611e9360dd7134ecaaf79fb3681d \
    --local-dir models/voyage_4_nano
  ```
- **Local classifier / offline MT (optional):** Install `.[classifier]` or `.[local-mt]` and place compatible checkpoints in `VRO_MODELS_DIR` (default `models/`). Run `check_setup` to see what is active.

## Datasets & Licenses

- **Default (`data-v6-nc`):** 95,180 dictionary entries across all 7 varieties, 278,251 corpus units (including SMUGRI-4 under CC BY-NC-SA 4.0, captured website/blog text with source-level labels, and the cleaned 77-story Public Domain *Mulk muigas* collection), 87,914 parallel pairs, and pooled word frequencies across all 7 varieties.
- **Permissive-only (`data-v2`):** Run `VRO_DATA_TAG=data-v2 make data` for the earlier dataset without noncommercial SMUGRI-4 material.
- See the [coverage and license audit](docs/public-data-audit.md), [source manifest](src/vro_mcp/sources-public.json), and [NOTICE.md](NOTICE.md).

Project code is **MIT licensed** ([LICENSE](LICENSE)). Dataset and GiellaLT notices are separate.
