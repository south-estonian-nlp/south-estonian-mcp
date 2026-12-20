<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="assets/banner-light.svg" />
  <img src="assets/banner-dark.svg" alt="South Estonian MCP — Võro, Seto, Mulgi, Tartu, Leivu, Lutsi, Kraasna" width="100%" />
</picture>

<br />

<h3>Ground any AI assistant in verified dictionaries, attested corpora, finite-state morphology,<br />WordNet relations, and purity linting for all 7 South Estonian languages.</h3>

<p>
  <a href="https://github.com/south-estonian-nlp/south-estonian-mcp/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/south-estonian-nlp/south-estonian-mcp/ci.yml?branch=main&style=flat-square&label=CI&labelColor=18181B" alt="CI Status" /></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP-COMPATIBLE-D91C2B?style=flat-square&labelColor=18181B" alt="MCP Compatible" /></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/PYTHON-3.11%2B-FAF8F4?style=flat-square&labelColor=18181B" alt="Python 3.11+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/LICENSE-MIT-D91C2B?style=flat-square&labelColor=18181B" alt="MIT License" /></a>
  <a href="https://huggingface.co/datasets/south-estonian-nlp/south-estonian-mcp-data"><img src="https://img.shields.io/badge/DATASET-HF%20v1-FAF8F4?style=flat-square&labelColor=18181B" alt="Dataset HF v1" /></a>
  <a href="https://huggingface.co/south-estonian-nlp/south-estonian-models"><img src="https://img.shields.io/badge/GIELLALT-v3.2%20FST-D91C2B?style=flat-square&labelColor=18181B" alt="GiellaLT v3.2 FST" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/OFFLINE-NO%20API%20KEYS-FAF8F4?style=flat-square&labelColor=18181B" alt="Offline No API Keys" /></a>
</p>

<p>
  <a href="#live-demos"><b>Live Demos</b></a> &nbsp;·&nbsp;
  <a href="#quick-start"><b>Quick Start</b></a> &nbsp;·&nbsp;
  <a href="#language-coverage"><b>Coverage</b></a> &nbsp;·&nbsp;
  <a href="#mcp-tools--resources"><b>Tools (25+)</b></a> &nbsp;·&nbsp;
  <a href="#optional-power-ups"><b>Power-Ups</b></a> &nbsp;·&nbsp;
  <a href="#datasets--licensing"><b>Datasets &amp; Licenses</b></a>
</p>

</div>

---

## Why South Estonian MCP?

Low-resource Finnic languages — **Võro, Seto, Mulgi, Tartu**, and the historical/endangered varieties **Leivu, Lutsi, and Kraasna** — suffer from heavy LLM hallucination and silent **Standard Estonian leakage**.

**South Estonian MCP** connects **Claude Code, Claude Desktop, Codex CLI, Cursor, ChatGPT**, and any other [Model Context Protocol](https://modelcontextprotocol.io) client to a local, verifiable linguistic stack — **completely offline, with zero API keys or GPU required** for the base install.

<div align="center">

| **7** | **69,289** | **362,437** | **47,178** | **274,597** | **25+** |
| :---: | :---: | :---: | :---: | :---: | :---: |
| South Estonian<br />Varieties | Dictionary<br />Entries | Attested Corpus<br />Sentences | Human Parallel<br />Pairs | LE-WordNet<br />Senses | Read-Only<br />MCP Tools |

</div>

> [!NOTE]
> **Pre-1.0:** Tools and versioned Hugging Face dataset releases (`v1`, `giella-v3.2`) are actively improved over time. Pin `VRO_DATA_REV` if you need a fixed, reproducible snapshot.

---

## Live Demos

<table>
  <tr>
    <td align="center" width="50%">
      <img src="assets/modal-setup-claude-code-usage-example.gif" alt="South Estonian MCP in Claude Code" width="100%" />
      <br />
      <sub><b>Claude Code + MCP</b> — Grounded lookup, corpus search &amp; proofing directly in your terminal</sub>
    </td>
    <td align="center" width="50%">
      <img src="assets/chatgpt-using-mcp-example.gif" alt="South Estonian MCP in ChatGPT" width="100%" />
      <br />
      <sub><b>Remote MCP over HTTP (Modal)</b> — Connecting hosted South Estonian tools to ChatGPT</sub>
    </td>
  </tr>
</table>

### What you can ask your AI

Once connected, your assistant automatically chains the right linguistic tools instead of guessing:

| Prompt | MCP Tool Chain |
| :--- | :--- |
| *"How do you say 'forest' or 'tomorrow' in Võro, Seto, and Mulgi, and show me real corpus examples?"* | `lookup_words` → `find_cognates` → `search_corpus` |
| *"Check this Võro paragraph for Standard Estonian influence, copula agreement, and spelling."* | `lint_text` → `check_purity_with_rules` → `spellcheck` → `grammar_check` |
| *"Inflect the Võro noun `kiil` across singular and plural cases, and check the grammar guide for negation."* | `generate_paradigm` → `get_grammar_resource` |
| *"Find synonyms, hypernyms, and human-translated sentences for `mõts` in Seto and Võro."* | `lookup_south_estonian_wordnet` → `get_south_estonian_wordnet_relations` → `search_parallel_examples` |

---

## Quick Start

Requires **Python 3.11+**. The base install works **100% offline** with no API keys or GPU — giving you instant full-text search across 69k dictionary entries, 362k attested sentences, 47k human parallel pairs, **LE-WordNet v0.2.0** (274k senses across 75k synsets), 76 grammar guides, and language-specific Estonian leakage rules.

```sh
git clone https://github.com/south-estonian-nlp/south-estonian-mcp.git
cd south-estonian-mcp
make install
make data                       # default: research edition from Hugging Face
# VRO_DATA_EDITION=open make data  # strictly openly licensed edition only
.venv/bin/south-estonian-mcp-check
```

> [!TIP]
> Want finite-state morphology, paradigm generation, and spellchecking for **Võro, Seto, and Mulgi** right away? Run `make giella` to fetch the prebuilt **GiellaLT v3.2** runtime bundle from Hugging Face. On Debian/Ubuntu, `make setup` installs the GiellaLT system binaries too.

### Connect Your MCP Client

#### Claude Code
```sh
claude mcp add south-estonian -- "$PWD/.venv/bin/south-estonian-mcp"
```

#### Codex CLI
```sh
codex mcp add south-estonian -- "$PWD/.venv/bin/south-estonian-mcp"
```

#### Claude Desktop, Cursor, Windsurf, or Generic JSON Config
Run `make local-url` to print a ready-to-paste `mcpServers` snippet pre-filled with your checkout path:

<details>
<summary><b>View example JSON configuration</b></summary>

```json
{
  "mcpServers": {
    "south-estonian": {
      "command": "/absolute/path/to/south-estonian-mcp/.venv/bin/south-estonian-mcp",
      "cwd": "/absolute/path/to/south-estonian-mcp"
    }
  }
}
```

</details>

#### Hosted / Remote MCP (Serverless on Modal)
Deploy a private stateless HTTP endpoint that **scales to zero on Modal's free tier** — ideal for ChatGPT, web clients, or shared teams. See [DEPLOY.md](DEPLOY.md).

---

## Language Coverage

Coverage in the `v1` Hugging Face release (`south-estonian-nlp/south-estonian-mcp-data`) + `giella-v3.2` runtime bundle:

| Variety | Code | Dictionary &amp; WordNet | Attested Corpus | Parallel Pairs | Grammar &amp; Leakage Rules | GiellaLT v3.2 *(optional)* |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Võro** | `vro` | ✅ Yes (144k WN senses) | ✅ Yes | ✅ Yes | ✅ Full guides + rules | ✅ Analyser, generator, speller, hyphenator |
| **Seto** | `seto` | ✅ Yes (58k WN senses) | ✅ Yes | ✅ Yes | ✅ Full guides + rules | ✅ Analyser, generator, speller |
| **Mulgi** | `mulgi` | ✅ Yes (57k WN senses) | ✅ Yes | ✅ Yes | ✅ Full guides + rules | ✅ Analyser, generator, speller |
| **Tartu** | `tartu` | ✅ Yes (12.7k WN senses) | 📊 Word frequencies | — | ✅ Full guides + rules | — |
| **Leivu** | `leivu` | ✅ Yes (487 WN senses) | 📊 Word frequencies | — | ✅ Full guides + rules | — |
| **Lutsi** | `lutsi` | ✅ Yes (1.6k WN senses) | 📊 Word frequencies | — | ✅ Full guides + rules | — |
| **Kraasna** | `kraasna` | ✅ Yes (363 WN senses) | 📊 Word frequencies | — | ✅ Full guides + rules | — |

---

## MCP Tools & Resources

### Tool Categories

| Category | Tools | What They Do |
| :--- | :--- | :--- |
| **Lexicon &amp; WordNet** | `lookup_words`, `search_dictionary_semantic`, `find_cognates`, `lookup_south_estonian_wordnet`, `get_south_estonian_wordnet_relations` | Multi-variety dictionary lookup, hybrid/vector semantic search (`voyage-4-large` index), cross-variety cognate discovery, and LE-WordNet synsets/relations (antonyms, hypernyms, hyponyms). |
| **Corpus &amp; Parallel** | `search_corpus`, `get_word_usage_examples`, `search_parallel_examples`, `word_exists_in_bag` | Attested real-world usage snippets with source attribution, human-translated bilingual pairs, and word frequency checks across all 7 varieties. |
| **Purity &amp; Proofing** | `lint_text`, `check_purity_with_rules`, `find_unknown_words`, `find_unrecognized_words`, `count_text` | Detect Standard Estonian leakage (inflectional endings, lexical false friends), copula agreement checks, OOV scanning, and corpus attestation checks. |
| **Morphology *(GiellaLT)*** | `analyze_word`, `generate_forms`, `generate_paradigm`, `suggest_correction`, `spellcheck`, `grammar_check` | Finite-state morphological analysis, full inflectional paradigms, ranked spelling suggestions, and sentence-level grammar diagnostics for Võro, Seto, and Mulgi. |
| **Translation &amp; ID** | `translate_mt`, `classify_language` | Machine translation via TartuNLP Neurotõlge (or optional local offline MT) and variety classification across South Estonian languages. |
| **References &amp; Health** | `get_grammar_resource`, `get_language_stats`, `check_setup` | Load curated Markdown grammar/orthography guides, inspect database statistics per language, and verify installed optional backends. |

<details>
<summary><b>Built-in MCP Resources (76 Markdown Guides) &amp; Legacy Aliases</b></summary>

#### MCP Resources
Clients that support MCP Resources can directly read:
- `vro://grammar/noun-cases` — Võro noun, adjective, numeral, and pronoun declension
- `vro://grammar/verb-conjugation` — Võro verb conjugation, moods, tenses, voice, and negation
- `vro://grammar/orthography-and-standard` — Võro alphabet, glottal stop `q`, palatalization, high `õ`, and Võro Institute norms
- `vro://guide/translator-prompt` — Step-by-step translator/post-editor workflow using these tools
- `southestonian://language/{lang}/{topic}` — Standardized guides for all 7 varieties (`vro`, `seto`, `mulgi`, `tartu`, `leivu`, `lutsi`, `kraasna`) across topics: `overview`, `nouns`, `verbs`, `vocabulary`, `sources`, `guide`, `pronouns`, `comparison`, `numerals`, `inflection-tables`, `paradigms`

#### Legacy Compatibility Aliases
For backwards compatibility with earlier Võro-only workflows, the server also exposes: `lookup_word`, `find_usage_examples`, `lint_estonian_leakage`, `find_estonian_leakage`, `spellcheck_vro`, `grammar_check_vro`, and `translate_vro`.

</details>

---

## Optional Power-Ups

The base install needs **nothing extra**. Add any of these modules when you want deeper linguistic or neural capabilities, then run `check_setup` to confirm what is active:

<details>
<summary><b>1. GiellaLT v3.2 Morphology &amp; Proofing (Võro, Seto, Mulgi)</b></summary>

Enables `analyze_word`, `generate_forms`, `generate_paradigm`, `suggest_correction`, `spellcheck`, and `grammar_check`:

```sh
make giella
```

Fetches the prebuilt experimental **GiellaLT v3.2** FSTs and `.zhfst` spellers from [`south-estonian-nlp/south-estonian-models`](https://huggingface.co/south-estonian-nlp/south-estonian-models) (GPL-3.0). Set `VRO_GIELLA_SHARE_DIR` to point to a custom bundle if you build your own with `make giella-build`.

</details>

<details>
<summary><b>2. Hybrid Semantic Vector Search (Voyage-4-Large Index + Local Voyage-4-Nano Queries)</b></summary>

Full-text search (FTS5) works out of the box. Both `v1` databases ship with **100% precomputed 512D Matryoshka `voyage-4-large` document vectors**. To embed queries locally offline (`search_dictionary_semantic` and `mode="hybrid"`), install the `semantic` extra and download the Apache-2.0 Voyage-4-Nano query encoder:

```sh
.venv/bin/pip install -e '.[semantic]'
.venv/bin/hf download voyageai/voyage-4-nano \
  --revision 433ece5e27a1611e9360dd7134ecaaf79fb3681d \
  --local-dir models/voyage_4_nano
```

</details>

<details>
<summary><b>3. Local Language Classifier &amp; Offline Neural MT</b></summary>

Install optional extras and place compatible checkpoints in `VRO_MODELS_DIR` (defaults to `models/`):

```sh
.venv/bin/pip install -e '.[classifier]'
.venv/bin/pip install -e '.[local-mt]'
```

`translate_mt` uses **TartuNLP Neurotõlge** by default for supported Võro directions, and can route to local models for offline translation and Seto transfer.

</details>

<details>
<summary><b>4. Serverless Hosting on Modal (Free Tier Friendly)</b></summary>

Host your own private, unguessable-URL MCP server on Modal that scales to zero when idle:

```sh
make deploy-release
```

See [DEPLOY.md](DEPLOY.md) for Modal volume hydration, secret management, and dataset edition selection, and [RELEASING.md](RELEASING.md) for dataset build pipelines.

</details>

---

## Datasets & Licensing

Two `v1` dataset editions are hosted on Hugging Face ([`south-estonian-nlp/south-estonian-mcp-data`](https://huggingface.co/datasets/south-estonian-nlp/south-estonian-mcp-data)) so you can choose between **strictly openly licensed** material and the broader **non-commercial &amp; research** bundle. Every row is exported directly from `vro-corpora` with 100% `voyage-4-large` vector coverage.

| Component | Edition / Tag | Scope &amp; Terms | Notes |
| :--- | :---: | :---: | :--- |
| **Project Code** | `v0.2.0` | **MIT** | Python server, scripts, docs, tests, Modal app ([LICENSE](LICENSE)) |
| **Openly Licensed Dataset** | `v1` / `open` | **Openly Licensed** *(CC BY-SA 4.0 / CC BY-SA 3.0 / CC BY 4.0 / Public Domain)* | 16,425 dict entries, 87,233 sentences (incl. cleaned 77-story PD *Mulk muigas*), 100% `voyage-4-large` vectors. Zero NC or scraped website text. Install: `VRO_DATA_EDITION=open make data` |
| **Non-Commercial &amp; Research Dataset** *(default)* | `v1` / `research` | **Non-Commercial &amp; Research Only** | 69,289 dict entries, 362,437 sentences (incl. SMUGRI-4 `CC BY-NC-SA 4.0`, Uma Leht glyph fixes, cleaned Seto EKI notation, and 24 captured website/blog sources retaining source-level terms), 47,178 human parallel pairs, 100% `voyage-4-large` vectors |
| **South Estonian WordNet** | `LE-WordNet v0.2.0` | **CC BY 4.0** | Bundled `lewn-public.xml`: 274,597 senses across 75,888 synsets, linked to Estonian Wordnet 2.7.0 &amp; Open English WordNet / CILI |
| **GiellaLT Runtime** | `giella-v3.2` | **GPL-3.0** | Separate optional FST/speller bundle for Võro, Seto, and Mulgi ([GiellaLT](https://giellalt.github.io/)) |

For full source-level attribution, license evidence, and build audits, see:
- [Coverage &amp; License Audit](docs/public-data-audit.md)
- [Source Manifest](src/vro_mcp/sources-public.json)
- [Third-Party Notices](NOTICE.md)

---

## Development & Testing

```sh
.venv/bin/pip install -e '.[dev]'
make test
```

---

## Citation

If you use **South Estonian MCP** in research, language technology, or preservation work, please cite it:

```bibtex
@software{south_estonian_mcp,
  title        = {South Estonian MCP: Grounded Linguistic Tools for Võro, Seto, Mulgi, Tartu, Leivu, Lutsi, and Kraasna},
  author       = {South Estonian NLP Contributors},
  year         = {2026},
  url          = {https://github.com/south-estonian-nlp/south-estonian-mcp},
  license      = {MIT}
}
```

---

<div align="center">
  <sub>Built for the preservation and open-source future of South Estonian languages · <b>Võro · Seto · Mulgi · Tartu · Leivu · Lutsi · Kraasna</b></sub>
</div>
