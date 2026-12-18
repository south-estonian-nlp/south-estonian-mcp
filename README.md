<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/banner-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/banner-light.svg" />
  <img src="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/banner-dark.svg" alt="South Estonian MCP — title above a woven South Estonian kirivöö belt" width="100%" />
</picture>

An MCP server that gives AI assistants dictionaries, corpora, morphology and proofing tools<br />for Võro, Seto, Mulgi, Tartu, Leivu, Lutsi and Kraasna.

<p>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP-server-D91C2B?style=flat-square&labelColor=18181B" alt="MCP server" /></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.11%2B-FAF8F4?style=flat-square&labelColor=18181B" alt="Python 3.11+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-D91C2B?style=flat-square&labelColor=18181B" alt="MIT License" /></a>
  <a href="https://github.com/south-estonian-nlp/south-estonian-mcp/releases"><img src="https://img.shields.io/badge/data-v6--nc-FAF8F4?style=flat-square&labelColor=18181B" alt="Dataset data-v6-nc" /></a>
</p>

</div>

Language models write South Estonian badly: they invent words and slip Standard Estonian forms into Võro or Seto text. This server lets them look things up instead. It runs locally, and only `translate_mt` needs a network connection.

It is pre-1.0. Tools and dataset releases still change; set `VRO_DATA_TAG` to pin a dataset version.

## Demo

<table>
  <tr>
    <td align="center" width="50%">
      <img src="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/modal-setup-claude-code-usage-example.gif" alt="South Estonian MCP in Claude Code" width="100%" />
      <br /><sub>Claude Code</sub>
    </td>
    <td align="center" width="50%">
      <img src="https://raw.githubusercontent.com/south-estonian-nlp/south-estonian-mcp/main/assets/chatgpt-using-mcp-example.gif" alt="South Estonian MCP in ChatGPT" width="100%" />
      <br /><sub>ChatGPT, through a server hosted on Modal</sub>
    </td>
  </tr>
</table>

Things you can ask once it is connected:

- "How do you say 'forest' in Võro, Seto and Mulgi? Show a real sentence for each."
- "Check this Võro paragraph for Standard Estonian forms and spelling mistakes."
- "Decline the Võro noun *mõts* in all cases."
- "Find synonyms and hypernyms for *mõts* in the South Estonian WordNet."

## Quick start

Requires Python 3.11+.

```sh
git clone https://github.com/south-estonian-nlp/south-estonian-mcp.git
cd south-estonian-mcp
make install
make data          # downloads the dataset (about 800 MB)
.venv/bin/south-estonian-mcp-check
```

Then add it to your client.

Claude Code:

```sh
claude mcp add south-estonian -- "$PWD/.venv/bin/south-estonian-mcp"
```

Codex CLI:

```sh
codex mcp add south-estonian -- "$PWD/.venv/bin/south-estonian-mcp"
```

Claude Desktop, Cursor and other clients: run `make local-url` to print a config snippet with your paths filled in. It looks like this:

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

To use it from ChatGPT or another web client, host it on Modal. See [DEPLOY.md](DEPLOY.md).

## Languages

Counts are from the default `data-v6-nc` dataset.

| Language | Dictionary entries | Corpus units | Parallel sentences | Morphology and spelling |
| :--- | ---: | ---: | ---: | :--- |
| Võro `vro` | 87,937 | 199,395 | 38,658 | analyser, generator, speller, hyphenator |
| Seto `seto` | 1,732 | 73,410 | 44,337 | analyser, generator, speller |
| Mulgi `mulgi` | 1,999 | 5,446 | 4,919 | analyser, generator, speller |
| Tartu `tartu` | 2,302 | – | – | – |
| Leivu `leivu` | 449 | – | – | – |
| Lutsi `lutsi` | 718 | – | – | – |
| Kraasna `kraasna` | 43 | – | – | – |

Tartu, Leivu, Lutsi and Kraasna have no running text in the dataset, only dictionary entries and word frequency lists. Leivu, Lutsi and Kraasna were language islands with few or no speakers left. Every language has grammar notes and Standard Estonian leakage rules.

Morphology and spelling come from experimental GiellaLT finite-state builds, installed with `make giella`. They are research builds, not official GiellaLT releases. The Võro one is a fork of [giellalt/lang-vro](https://github.com/giellalt/lang-vro).

## Tools

| Group | Tools |
| :--- | :--- |
| Dictionary and WordNet | `lookup_words`, `search_dictionary_semantic`, `find_cognates`, `lookup_south_estonian_wordnet`, `get_south_estonian_wordnet_relations` |
| Corpus | `search_corpus`, `get_word_usage_examples`, `search_parallel_examples`, `word_exists_in_bag` |
| Proofing | `lint_text`, `check_purity_with_rules`, `find_unknown_words`, `find_unrecognized_words`, `count_text` |
| Morphology (needs `make giella`) | `analyze_word`, `generate_forms`, `generate_paradigm`, `suggest_correction`, `spellcheck`, `grammar_check` |
| Translation and language ID | `translate_mt` (TartuNLP Neurotõlge), `classify_language` |
| Other | `get_grammar_resource`, `get_language_stats`, `check_setup` |

Corpus results come with their source. Run `check_setup` to see which optional parts are installed.

<details>
<summary>MCP resources and old tool names</summary>

Grammar notes are also exposed as MCP resources:

- `vro://grammar/noun-cases`, `vro://grammar/verb-conjugation`, `vro://grammar/orthography-and-standard`
- `vro://guide/translator-prompt`, a workflow for translating and post-editing with these tools
- `southestonian://language/{lang}/{topic}` for each language. Topics: `overview`, `nouns`, `verbs`, `vocabulary`, `sources`, `guide`, `pronouns`, `comparison`, `numerals`, `inflection-tables`, `paradigms`

Old Võro-only tool names still work: `lookup_word`, `find_usage_examples`, `lint_estonian_leakage`, `find_estonian_leakage`, `spellcheck_vro`, `grammar_check_vro`, `translate_vro`.

</details>

## Optional components

The base install covers everything except the components below.

GiellaLT morphology and spelling for Võro, Seto and Mulgi. Downloads from [Hugging Face](https://huggingface.co/south-estonian-nlp/south-estonian-models) (GPL-3.0). Use `make giella-build` to build it yourself.

```sh
make giella
```

Semantic search for `search_dictionary_semantic` and `mode="hybrid"`. Full-text search works without it.

```sh
.venv/bin/pip install -e '.[semantic]'
.venv/bin/hf download voyageai/voyage-4-nano \
  --revision 433ece5e27a1611e9360dd7134ecaaf79fb3681d \
  --local-dir models/voyage_4_nano
```

Language classifier and offline translation models. Put the checkpoints in `VRO_MODELS_DIR` (default `models/`).

```sh
.venv/bin/pip install -e '.[classifier]'
.venv/bin/pip install -e '.[local-mt]'
```

## Data and licences

| Part | Version | Licence |
| :--- | :--- | :--- |
| Code | `v0.2.0` | MIT ([LICENSE](LICENSE)) |
| Dataset, default | `data-v6-nc` | Non-commercial and research use. Includes SMUGRI-4 (CC BY-NC-SA 4.0) and website text under its original terms. |
| Dataset, open | `data-v2` | Open licences only (CC BY-SA 4.0, CC BY 4.0, public domain). Install with `VRO_DATA_TAG=data-v2 make data`. |
| South Estonian WordNet | `LE-WordNet v0.1.0` | CC BY 4.0 |
| GiellaLT builds | `giella-v3.2` | GPL-3.0 |

Sources and licences for each part of the data are listed in the [data audit](docs/public-data-audit.md), the [source manifest](src/vro_mcp/sources-public.json) and [NOTICE.md](NOTICE.md).

## Related

- [South Estonian NLTK](https://github.com/south-estonian-nlp/south-estonian-nltk), a Python toolkit for tokenizing, tagging and analysing these languages. Its corpus readers work with this server's database.

## Mentioned in

- Niko Partanen, Erik Axelson, Mika Hämäläinen and Jack Rueter. 2026. [UralicMCP within infrastructure of the Language Bank of Finland](https://aclanthology.org/2026.iwclul-1.1/). In *Proceedings of the 11th International Workshop on Computational Linguistics for Uralic Languages (IWCLUL 2026)*, ACL.

## Citation

```bibtex
@software{south_estonian_mcp,
  title  = {South Estonian MCP},
  author = {{South Estonian NLP contributors}},
  year   = {2026},
  url    = {https://github.com/south-estonian-nlp/south-estonian-mcp},
}
```

GitHub's "Cite this repository" button uses [CITATION.cff](CITATION.cff).
