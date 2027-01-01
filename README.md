<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/banner-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/banner-light.svg" />
  <img src="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/banner-dark.svg" alt="South Estonian MCP: Võro, Seto, Mulgi, Tartu, Leivu, Lutsi, Kraasna" width="100%" />
</picture>

<br />

<h3>Ground any AI assistant in verified dictionaries, attested corpora, finite-state morphology,<br />WordNet relations, and purity linting for all 7 South Estonian languages.</h3>

<p>
  <a href="https://github.com/south-estonian-nlp/south-estonian-mcp/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/south-estonian-nlp/south-estonian-mcp/ci.yml?branch=main&style=flat-square&label=CI&labelColor=18181B" alt="CI Status" /></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP-COMPATIBLE-D91C2B?style=flat-square&labelColor=18181B" alt="MCP Compatible" /></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/PYTHON-3.11%2B-FAF8F4?style=flat-square&labelColor=18181B" alt="Python 3.11+" /></a>
  <a href="https://pypi.org/project/south-estonian-mcp/"><img src="https://img.shields.io/pypi/v/south-estonian-mcp?style=flat-square&label=PYPI&color=FAF8F4&labelColor=18181B" alt="PyPI version" /></a>
  <a href="https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/LICENSE"><img src="https://img.shields.io/badge/LICENSE-MIT%20%2B%20APACHE--2.0-D91C2B?style=flat-square&labelColor=18181B" alt="MIT and Apache-2.0 licences" /></a>
  <a href="https://huggingface.co/datasets/south-estonian-nlp/south-estonian-mcp-data"><img src="https://img.shields.io/badge/DATASET-HF%20v1.3.0-FAF8F4?style=flat-square&labelColor=18181B" alt="Dataset HF v1.3.0" /></a>
  <a href="https://huggingface.co/south-estonian-nlp/south-estonian-giellalt"><img src="https://img.shields.io/badge/GIELLALT-v3.8.1%20FST-D91C2B?style=flat-square&labelColor=18181B" alt="GiellaLT v3.8.1 FST" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/LOCAL-NO%20API%20KEYS-FAF8F4?style=flat-square&labelColor=18181B" alt="Runs locally, no API keys" /></a>
</p>

<p>
  <a href="#live-demo"><b>Live Demo</b></a> &nbsp;·&nbsp;
  <a href="#quick-start"><b>Quick Start</b></a> &nbsp;·&nbsp;
  <a href="#language-coverage"><b>Coverage</b></a> &nbsp;·&nbsp;
  <a href="#mcp-tools--resources"><b>Tools (27)</b></a> &nbsp;·&nbsp;
  <a href="#hosting"><b>Hosting</b></a> &nbsp;·&nbsp;
  <a href="#datasets--licensing"><b>Datasets &amp; Licenses</b></a>
</p>

</div>

---

## Why South Estonian MCP?

Frontier models already write surprisingly good Võro and decent Mulgi. What is harder is knowing when to trust a particular word, form or sentence, especially if you don't speak the language yourself. This server gives your assistant sources to check against: dictionaries and grammar guides for **Võro, Seto, Mulgi, Tartu, Leivu, Lutsi and Kraasna**, plus real corpus sentences and morphology tools for Võro, Seto and Mulgi.

**South Estonian MCP** connects **Claude Code, Claude Desktop, Codex CLI, Cursor, ChatGPT**, and any other [Model Context Protocol](https://modelcontextprotocol.io) client to a local set of language tools (no API keys or GPU required). After setup, everything runs locally on your computer.

<div align="center">

| **7** | **87,199** | **362,437** | **78,303** | **252,783** | **27** |
| :---: | :---: | :---: | :---: | :---: | :---: |
| South Estonian<br />Varieties | Dictionary<br />Entries | Attested Corpus<br />Sentences | Human Parallel<br />Pairs | LE-WordNet<br />Senses | Read-Only<br />MCP Tools |

</div>

> [!NOTE]
> **Pre-1.0:** Tools and versioned Hugging Face dataset releases (`v1.3.0`, `giella-v3.8.1`) are actively improved over time. Pin `VRO_DATA_REV` if you need a fixed, reproducible snapshot.

---

## Live Demo

<div align="center">
  <img src="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/chatgpt-using-mcp-example.gif" alt="South Estonian MCP in ChatGPT" width="70%" />
  <br />
  <sub>Hosted South Estonian tools connected to ChatGPT (<b>remote MCP over HTTP on Modal</b>)</sub>
</div>

### What you can ask your AI

Once connected, your assistant can combine these tools to look things up and check its own writing. These are made-up examples, and the assistant picks the tools itself, so the actual calls may differ:

| Example prompt | Tools that can help |
| :--- | :--- |
| *"How do you say 'forest' or 'tomorrow' in Võro, Seto, and Mulgi, and show me real corpus examples?"* | `lookup_words`, `find_cognates`, `search_corpus` |
| *"Check this Võro paragraph for Standard Estonian influence, copula agreement, and spelling."* | `lint_text`, `check_purity`, `spellcheck`, `grammar_check` |
| *"Inflect the Võro noun `kiil` across singular and plural cases, and check the grammar guide for negation."* | `generate_paradigm`, `get_grammar_resource` |
| *"Find synonyms, hypernyms, and human-translated sentences for `mõts` in Seto and Võro."* | `lookup_south_estonian_wordnet`, `get_south_estonian_wordnet_relations`, `search_parallel_examples` |

---

## Quick Start

Requires **Python 3.11+**, no API keys and no GPU.

```sh
pip install south-estonian-mcp     # or: uv tool install south-estonian-mcp
south-estonian-mcp setup           # dataset + GiellaLT files into ~/.cache/south-estonian-mcp
south-estonian-mcp check           # what is installed
```

`setup` downloads about 0.8 GB and uses about 3 GB of disk. `setup --edition open` leaves out website text of unknown licence; both editions are for **noncommercial use**. Set `VRO_DATA_DIR` to keep the files elsewhere.

What comes from where:

| Part | How it gets installed |
| :--- | :--- |
| Server, 76 grammar guides, leakage rules, language identification | inside the pip package |
| Dictionaries, corpus, WordNet | `setup --data` |
| Morphology and spelling (Võro, Seto, Mulgi) | `setup --giella`; runs in Python, no system packages needed |
| Better spelling suggestions | optional system package `hfst-ospell` (in the Docker image) |
| Grammar rules (Võro, Seto, Mulgi) | inside the pip package; they need the files from `setup --giella` |
| Native Divvun checker in `grammar_check` | optional program `divvun-checker` (in the Docker image for Intel/AMD); `setup --giella` then fetches its rule files for Võro, Seto and Mulgi (190 MB). Without it, `grammar_check` uses the built-in rules |
| Offline translation (Väike Vanker) | `pip install 'south-estonian-mcp[local-mt]'`, then `setup --mt`; offline MT across `vro`, `seto`, `mulgi`, `et`, `en`, and `fi` in all directions |
| Search by meaning | `pip install 'south-estonian-mcp[semantic]'`, then `setup --semantic` |

When you upgrade from server 0.3.0 or older, run `south-estonian-mcp setup --data --semantic --force` once. Search by meaning needs data `v1.3.0` and the new model together. If you use offline translation, reinstall the `local-mt` extra and run `south-estonian-mcp setup --mt` to get the faster CPU version.

### Docker

```sh
docker run --rm -v south-estonian-data:/data ghcr.io/south-estonian-nlp/south-estonian-mcp setup
claude mcp add south-estonian -- docker run --rm -i -v south-estonian-data:/data ghcr.io/south-estonian-nlp/south-estonian-mcp
```

For an HTTP server on `http://localhost:8000/mcp`, clone the repository and run `docker compose run --rm mcp setup` and `docker compose up`. It answers only to `localhost`; to reach it by another name, change `MCP_ALLOWED_HOSTS` in `compose.yaml`. The `:full` image also has what `setup --mt --semantic` needs, for offline translation and search by meaning (Intel/AMD only).

### Connect Your MCP Client

```sh
claude mcp add south-estonian -- south-estonian-mcp    # Claude Code
codex mcp add south-estonian -- south-estonian-mcp     # Codex CLI
```

Claude Desktop, Cursor, Windsurf and other clients with a JSON config:

```json
{ "mcpServers": { "south-estonian": { "command": "south-estonian-mcp" } } }
```

If the client does not find the command, use the full path that `which south-estonian-mcp` prints.

#### Hosted / Remote MCP (Serverless on Modal)
Deploy a private stateless HTTP endpoint that **scales to zero on Modal's free tier**. It works well for ChatGPT, web clients, or shared teams. See [DEPLOY.md](https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/DEPLOY.md).

---

## Language Coverage

Coverage in the `v1.3.0` Hugging Face release (`south-estonian-nlp/south-estonian-mcp-data`) + `giella-v3.8.1` runtime bundle:

| Variety | Code | Dictionary &amp; WordNet | Attested Corpus | Parallel Pairs | Grammar &amp; Leakage Rules | GiellaLT v3.8.1 *(optional)* |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Võro** | `vro` | ✅ Yes (137k WN senses) | ✅ Yes | ✅ Yes | ✅ Full guides + rules | ✅ Analyser, generator, speller, hyphenator |
| **Seto** | `seto` | ✅ Yes (49k WN senses) | ✅ Yes | ✅ Yes | ✅ Full guides + rules | ✅ Analyser, generator, speller |
| **Mulgi** | `mulgi` | ✅ Yes (46k WN senses) | ✅ Yes | ✅ Yes | ✅ Full guides + rules | ✅ Analyser, generator, speller |
| **Tartu** | `tartu` | ✅ Yes (17.6k WN senses) | 📊 Word frequencies | No | ✅ Full guides + rules | No |
| **Leivu** | `leivu` | ✅ Yes (971 WN senses) | No | No | ✅ Full guides + rules | No |
| **Lutsi** | `lutsi` | ✅ Yes (1.8k WN senses) | No | No | ✅ Full guides + rules | No |
| **Kraasna** | `kraasna` | ✅ Yes (39 WN senses) | No | No | ✅ Full guides + rules | No |

---

## MCP Tools & Resources

Tools answer with compact JSON. Long answers are shortened to about 20,000 characters by leaving out whole results, never by cutting JSON; `_truncated` tells what was left out, and `max_chars` raises the limit. Source links are left out unless you pass `include_urls=true`; licences are in the [dataset card](https://huggingface.co/datasets/south-estonian-nlp/south-estonian-mcp-data).

### Tool Categories

| Category | Tools | What They Do |
| :--- | :--- | :--- |
| **Lexicon &amp; WordNet** | `lookup_words`, `search_dictionary_semantic`, `find_cognates`, `lookup_south_estonian_wordnet`, `get_south_estonian_wordnet_relations` | Multi-variety dictionary lookup (also by inflected form or older spelling), hybrid/vector semantic search (`south-estonian-embeddings` v3 index), cross-variety cognate discovery, and LE-WordNet synsets/relations (antonyms, hypernyms, hyponyms). |
| **Corpus &amp; Parallel** | `search_corpus`, `get_word_usage_examples`, `find_word_combinations`, `search_parallel_examples`, `word_exists_in_bag` | Attested real-world usage snippets with source attribution, human-translated bilingual pairs, and word frequency checks across all 7 varieties. |
| **Purity &amp; Proofing** | `lint_text`, `check_purity`, `find_unknown_words`, `find_unrecognized_words`, `count_text` | Find Standard Estonian words by combining ending rules, the GiellaLT analyser, Estonian vocabulary and language identification; grammar rules, OOV scanning, and corpus attestation checks. |
| **Morphology *(GiellaLT)*** | `analyze_word`, `generate_forms`, `convert_estonian_forms`, `generate_paradigm`, `suggest_correction`, `spellcheck`, `grammar_check` | Finite-state morphological analysis, Estonian-to-South-Estonian form conversion (via optional Vabamorf), full inflectional paradigms, hyphenation, ranked spelling suggestions, and a sentence-level check with native Divvun `.zcheck` checkers (27 mostly experimental grammar rules) for Võro, Seto, and Mulgi. |
| **Translation &amp; ID** | `translate_mt`, `classify_language` | Offline machine translation via Väike Vanker (`vro`, `seto`, `mulgi`, `et`, `en`, `fi` in all directions) and variety classification across South Estonian languages. |
| **References &amp; Health** | `get_grammar_resource`, `get_language_stats`, `check_setup` | Load curated Markdown grammar/orthography guides, inspect database statistics per language, and verify installed optional backends. |

<details>
<summary><b>Built-in MCP Resources (76 Markdown Guides)</b></summary>

#### MCP Resources
Clients that support MCP Resources can directly read:
- `vro://grammar/noun-cases`: Võro noun, adjective, numeral, and pronoun declension
- `vro://grammar/verb-conjugation`: Võro verb conjugation, moods, tenses, voice, and negation
- `vro://grammar/orthography-and-standard`: Võro alphabet, glottal stop `q`, palatalization, high `õ`, and Võro Institute norms
- `vro://guide/translator-prompt`: Step-by-step translator/post-editor workflow using these tools
- `southestonian://language/{lang}/{topic}`: Standardized guides for all 7 varieties (`vro`, `seto`, `mulgi`, `tartu`, `leivu`, `lutsi`, `kraasna`) across topics: `overview`, `nouns`, `verbs`, `vocabulary`, `sources`, `guide`, `pronouns`, `comparison`, `numerals`, `inflection-tables`, `paradigms`

</details>

---

## Hosting

<details>
<summary><b>Serverless Hosting on Modal (Free Tier Friendly)</b></summary>

Host your own private, unguessable-URL MCP server on Modal that scales to zero when idle:

```sh
make deploy-release
```

See [DEPLOY.md](https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/DEPLOY.md) for Modal volume hydration, secret management, and dataset edition selection, and [RELEASING.md](https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/RELEASING.md) for dataset build pipelines.

</details>

---

## Datasets & Licensing

Two `v1.3.0` dataset editions are hosted on Hugging Face ([`south-estonian-nlp/south-estonian-mcp-data`](https://huggingface.co/datasets/south-estonian-nlp/south-estonian-mcp-data)). **Both are for noncommercial use**, because they include SMUGRI-4 material under CC BY-NC-SA 4.0. `research` also includes text captured from websites, which keeps its own source terms. Every corpus text, translation and definition has a vector for semantic search.

| Component | Edition / Tag | Scope &amp; Terms | Notes |
| :--- | :---: | :---: | :--- |
| **Project Code** | `v0.4.0` | **MIT** | Python server, scripts, docs, tests, Modal app ([LICENSE](https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/LICENSE)) |
| **Language Identification Model** | in the package | **Apache-2.0** | Weights of [south-estonian-langid](https://huggingface.co/south-estonian-nlp/south-estonian-langid) |
| **Open Dataset** | `v1.3.0` / `open` | **Noncommercial** *(open licences incl. CC BY-NC-SA 4.0)* | 87,199 dict entries, 377,601 sentences, 77,460 human parallel pairs, `south-estonian-embeddings` v3 vectors. No scraped website text. Install: `south-estonian-mcp setup --edition open` |
| **Research Dataset** *(default)* | `v1.3.0` / `research` | **Noncommercial research only** | The open dataset plus 24 captured website sources whose reuse terms are unknown: 87,199 dict entries, 385,356 sentences, 78,301 human parallel pairs, `south-estonian-embeddings` v3 vectors |
| **South Estonian WordNet** | `LE-WordNet v0.1.2` | **CC BY 4.0** *(source dictionaries keep their own terms)* | Bundled `lewn-public.xml`: 252,783 senses for 59,297 concepts, linked to Estonian Wordnet 2.7.0 &amp; Open English WordNet / CILI |
| **GiellaLT Runtime** | `giella-v3.8.1` | **GPL-3.0** | Separate optional FST/speller bundle for Võro, Seto, and Mulgi ([GiellaLT](https://giellalt.github.io/)) |

For full source-level attribution, license evidence, and build audits, see:
- [Coverage &amp; License Audit](https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/docs/public-data-audit.md)
- [Source Manifest](https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/src/vro_mcp/sources-public.json)
- [Third-Party Notices](https://github.com/south-estonian-nlp/south-estonian-mcp/blob/main/NOTICE.md)

---

## Development & Testing

```sh
git clone https://github.com/south-estonian-nlp/south-estonian-mcp.git && cd south-estonian-mcp
make install data giella    # files go to data/ in the checkout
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
