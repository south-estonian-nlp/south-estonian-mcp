# Public data coverage and licenses

## Current builder

The `open` build includes licensed noncommercial collections. The `research` build also accepts registered website captures. Historical release figures below describe older builds.

Within a language, source and document, the builder uses sentences and utterances first. It falls back to paragraphs and finally document text when finer units are absent. Frequencies and vectors use the same selected units. The public word table omits private evidence links. The server resolves integer example_unit_id values against corpus_units.id in the same file and falls back to full-text search. Texts without a stored vector are embedded in batches with `south-estonian-embeddings` v3, so every vector comes from the same model. Legacy archives use textual unit_id values.

The default frequency is the count in this edition. The MCP and SDK builders accept an optional local `--reviewed-works` TSV with columns `lang`, `source_slug`, `doc_id`, `work_id` and optionally `copy_id`. Include only works reviewed for independence from each other and the public edition. Use one work ID per owner or publication and one `copy_id` per distinct text, shared by its copies. Never publish this TSV. Copies of one text contribute their maximum per-form count once and distinct texts add up. Without `copy_id`, all documents of a work are treated as copies. Private counts are added only when at least two independent works attest the form. Kraasna, Leivu and Lutsi use explicit public sources only. A pooled-only form has no example pointer. Exact pooled counts can reveal the combined private contribution by subtraction.

LE-WordNet keeps every word that a dictionary has, in all seven varieties. Each sense names its dictionaries in `dc:source` and `NOTICE` credits them. Other words must appear in the public word list, which holds words from released text or from at least two independently owned private works. Estonian definitions copied from dictionaries without cleared terms are left out.

The builder reads `data/analysis/language_id/corpus_runs/latest.json` under the supplied corpus root and selects the highest-confidence matching window per unit and declared language. Unmatched text runs through the local calibrated XLM-R context classifier. Supply `--classification-sqlite` and `--lid-model` to override the paths. The export environment needs NumPy, psycopg, PyTorch and Transformers. Scores use thousandths. Model disagreements are warnings and do not replace the declared language.


## Initial noncommercial edition (data-v3-nc)

This release adds four components from the exact pinned TartuNLP distribution
at revision `902597137be2310f03f5b33292cb01c7585d639b`. The dataset's
CC BY-NC-SA 4.0 grant applies to these imports. Direct scrapes from the
same publishers have separate rights. The earlier `data-v2` is available
with its original permissive source selection.
[Pinned dataset card](https://huggingface.co/datasets/tartuNLP/smugri4-data/blob/902597137be2310f03f5b33292cb01c7585d639b/README.md)
[Pinned component credits](https://huggingface.co/datasets/tartuNLP/smugri4-data/blob/902597137be2310f03f5b33292cb01c7585d639b/corpus_source.md)

| Added component | Corpus units | Estonian pairs | Dictionary entries |
| --- | ---: | ---: | ---: |
| Uma Leht | 69,892 | – | – |
| Setomaa, 2020 onward | 9,969 | – | – |
| Võro `laused_n` provider usage examples | 30,201 | 30,201 | – |
| Võro `vasted_n` provider phrase equivalents | – | – | 78,755 |
| **Total added** | **110,062** | **30,201** | **78,755** |
| **Whole v3 dataset** | **203,988** | **37,453** | **95,180** |

News is deduplicated by language and normalized paragraph text. For
`laused_n`, the importer deduplicates exact normalized pairs and excludes
identical sides and ambiguous provider separators. The `vasted_n` rows
represent lexical and phrase groups. Their counts do not measure unique
headwords. Every new result can be traced to the exact upstream file.
The new rows are searchable by full text.

## Expanded noncommercial edition (data-v4-nc)

The official SMUGRI-4 package terms apply to the additional South Estonian
components from the same pinned revision. The importer verifies provenance,
retains attribution and deduplicates rows. The earlier permissively licensed
versions of the fiction, newspaper and parallel corpora remain available.

| Provider component added since v3 | Corpus units | Stored bilingual pairs |
| --- | ---: | ---: |
| `ilo` fiction | 9,132 | 0 |
| `setomaa` older newspaper archive | 6,609 | 0 |
| `vro-est` parallel corpus | 1,203 | 1,187 |
| `cifu_poordamine` appeal | 6 | 18 |
| `mes1` Mulgi dictionary examples | 4,919 | 4,919 |
| `sto1` Seto dictionary examples | 44,341 | 44,337 |
| **Total added** | **66,210** | **50,461** |
| **Whole v4 dataset** | **270,198** | **87,914** |

The EKI entries are searchable usage examples with contextual Estonian
equivalents. Four previously flagged Seto target glosses were omitted.
The appeal includes Estonian, English and German sides. The parallel corpus
keeps paired lines where source and target boundaries match and uses
document-level pairs otherwise. The server returns excerpts for long documents.
Public dictionary phrase entries total
95,180, unchanged from v3. Independent acquisitions of newspaper,
dictionary, and Facebook text retain their separate rights status.

## Cleaned Mulk muigas refresh (data-v6-nc)

This release replaces the legacy 27-unit OCR snapshot of *Mulk muigas: mulgi nallakogu* (Public Domain, DIGAR) with the cleaned 77-story extraction (`391` paragraph units) and normalizes the `mulgimaa_portal` source slug. Total public coverage is `278,251` corpus units (`199,395` Võro, `73,410` Seto, `5,446` Mulgi), `87,914` bilingual pairs, and `95,180` dictionary entries across all seven varieties.

## HTML website text and expanded word frequencies (data-v5-nc)

This release adds 7,973 text units from 1,399 documents
across 25 website and blog sources. Their source records use `unknown`
for redistribution terms. Every document has a URL backed by a saved HTML
capture and is searchable through the corpus index. The Mulgimaa portal
rescrape contributes 284 units from 63 documents. The legacy Mulgimaa local
file collection is excluded from the website text and the word frequencies.
The source manifest and bundled notice identify the terms for each source.

The public database can serve pooled counts from the unified and public
corpora across all seven varieties. A form is included when it occurs in
at least two documents. The builder uses the finest available text units
for each document and counts matching text units shared by the two
databases once. Website input must have a verified HTML capture. The table
stores word forms and counts, with no links to
individual documents or usage examples. Some input sources have unknown
redistribution terms. The bundled notice records this for the aggregate.

## v2 permissive baseline

The v2 public build uses licenses and public-domain notices that support
redistribution and adaptation, including commercial use. The builder admits
sources by exact identity. The counts are rows and may include several senses
or examples for the same term.

| Variety | Corpus units | Dictionary entries | Stored translations |
| --- | ---: | ---: | ---: |
| Võro | 83,755 | 9,182 | 7,252 |
| Seto | 10,144 | 1,732 | 0 |
| Mulgi | 27 | 1,999 | 0 |
| Tartu | 0 | 2,302 | 0 |
| Leivu | 0 | 449 | 0 |
| Lutsi | 0 | 718 | 0 |
| Kraasna | 0 | 43 | 0 |
| **Total** | **93,926** | **16,425** | **7,252** |

Stored translations in the v2 build are human Võro–Estonian examples.
They include 7,238 pairs from the publisher's line-aligned archive and 14
previously verified pairs. Three archive files with unequal line counts were
skipped for automatic line alignment.

The earlier public release had 43,503 corpus segments. The new total is 2.16
times as large by row count, with different segmentation. The earlier
dictionary had 6,637 language-term rows in a concept schema. Its row count is
in a different unit from the unified entry count. The new release adds
1,306 Estonian IDS glosses joined by concept and has dictionary coverage in all
seven varieties.

The release builder prints the counts from the input and rebuilt database.
It reconstructs word frequencies and search indexes from approved content.
It includes 23,557 vectors for corpus units, 13,819 vectors for dictionary
definitions, and 14 vectors for translations. The remaining rows are available
through full-text search.

## License evidence

- **Väike murdesõnastik.** EKI distributes the exact electronic text and
  locality files on its reuse downloads page. The local import points to the
  same `vms.t` source. The dictionary's row on EKI's downloads page carries
  the Public Domain Mark 1.0. The public build includes 12,509 entries and
  retains EKI as the source.
  [EKI reuse terms](https://arhiiv.eki.ee/litsents/)
  [Edition download](https://arhiiv.eki.ee/litsents/vaba/dl.cgi?D=vms)
- **Mulk muigas.** DIGAR marks the exact 2021 edition Public Domain. This
  contributes 27 Mulgi corpus units.
  [National Library catalog](https://www.digar.ee/arhiiv/et/raamatud/184835)
- **Setomaa.** The permitted corpus is the licensed 2006–2013 distribution.
  The download agreement identified CC BY-SA 3.0.
  [META-SHARE distribution](https://metashare.ut.ee/repository/browse/setomaa-newspaper-corpus/3303e60ca0d411eebb4773db10791bcf2d01e0b55ce2419db34ef402460a1c99/)
- **Synaq.** The official catalog lists the portal under a proprietary license
  and is excluded unless a specific dictionary export is granted by the Võro Institute.
  [META-SHARE record](https://metashare.ut.ee/repository/browse/sunaqorg-web-dictionary-of-voro-and-seto-languages/4b3cdd6ca0d411eebb4773db10791bcf741086378b9d4181b1395028dc86e5c2/)
- **EKI dictionaries.** The EMS catalog says CC BY for an `a–pari` edition
  whose availability is under negotiation. The 2011 Old Võru record says
  CC BY with a Share Alike restriction and is also under negotiation. The
  Mulgi record describes the 2013 edition, alongside academic/noncommercial
  restrictions. The 2025 Mulgi import and the SESS query interface need an
  explicit grant for their respective editions.
  [EMS](https://metashare.ut.ee/repository/browse/dictionary-of-estonian-dialects/366a688ca0d411eebb4773db10791bcf139297a68a5244c7ad493eb7528123f6/)
  [Old Võru](https://metashare.ut.ee/repository/browse/the-dictionary-of-old-voru-dialect/1d52ecf8a0d411eebb4773db10791bcf646c54ddd9dd4004a4377915f5dc4b8f/)
  [Mulgi 2013](https://metashare.ut.ee/repository/browse/the-dictionary-of-the-mulgi-dialect/04eb195ca0d411eebb4773db10791bcf49f63692e3f54a6a8b9ddbe8050d182d/)
  [SESS](https://arhiiv.eki.ee/dict/setoeri/)
- **Estonian Dialect Corpus.** The catalog specifies restricted use under
  CLARIN ACA. The four local varieties account for 46,628 units.
  [META-SHARE record](https://metashare.ut.ee/repository/browse/estonian-dialect-corpus/fa3c4b2aa0d311eebb4773db10791bcfd02e3a0c0eca4e46bf2eeccb5187625d/)
- **SMUGRI-4.** The 216,980 Võro and Seto corpus rows carry a coarse local
  CC BY-NC-SA label. The provider reports mixed licenses on the underlying
  works. Verify the license and attribution per original component, and
  verify the target side before sharing pairs.
  [Provider data card](https://huggingface.co/datasets/tartuNLP/smugri4-data)
- **Uma Leht.** The 116,361 imported units have no verified redistribution
  grant. The catalog lists the corpus search service as proprietary.
  [META-SHARE catalog](https://metashare.ut.ee/repository/search/?q=eesti+korpus&selected_facets=availabilityFilter_exact%3ANot+Available+Through+Meta+Share&selected_facets=licenceFilter_exact%3AProprietary&selected_facets=resourceTypeFilter_exact%3AtoolService&sort=resourcetype_asc)
- **Lutsi historical material.** Kallas's 1900 source is a promising candidate
  for a fresh extraction. The existing 927 units came from a modern annotated
  web edition. Match the original printing before importing them.
  [Archive editions](https://www.folklore.ee/muinasjutt/)

The two Facebook sources account for 1,780 corpus units and 1,675 translations.
They are excluded along with sources lacking a verified grant. The temporary
WordNet tools and data are outside this release.

## SMUGRI-4 components

TartuNLP reports 3,266,531 Võro tokens, 283,598 Setu tokens, and 26,895 Mulgi
tokens. The downloadable collection carries CC BY-NC-SA 4.0. This permits
public noncommercial sharing with credit and share-alike. Original-source
terms vary. [Dataset card](https://huggingface.co/datasets/tartuNLP/smugri4-data)
[License deed](https://creativecommons.org/licenses/by-nc-sa/4.0/)

| Provider component | Evidence and public coverage |
| --- | --- |
| `ilo` | The licensed original fiction corpus is already used by the public MCP. |
| `setomaa` | The original licensed 2006–2013 Setomaa archive is already used by the public MCP. |
| `vro-est` | The original licensed parallel corpus provides the public MCP's human pairs. |
| `setomaa_2020jne`, `umaleht` | Separate newspaper material. Unrestricted redistribution grant unverified. |
| `laused_n`, `vasted_n` | Examples and equivalent phrases. A separate unrestricted grant is unverified. |
| `cifu_poordamine` | Appeal text. Unrestricted redistribution grant unverified. |
| `eki_dictionary` | Seto and Mulgi dictionary examples. The package carries the noncommercial label. Exact edition rights need confirmation. |

The [provider source list](https://huggingface.co/datasets/tartuNLP/smugri4-data/blob/main/corpus_source.md)
identifies each component. The public release uses the original licensed
distributions of the three matched components alongside verified noncommercial
SMUGRI-4 imports.

## Highest-impact improvements

1. Recover permissively licensed SMUGRI components by matching provider
   files to the original publications. This is the largest available pool of
   corpus rows. Keep explicit evidence for both sides of each translation.
2. Ask EKI for exact reusable exports of EMS, Mulgi and Seto. A grant covering
   the imported EMS alone would yield up to 48,291 dictionary rows across the
   varieties, including the ones with the least public data. Ask the Võro
   Institute for the Synaq dictionary export in parallel.
3. Complete embedding coverage and promote attributable GiellaLT Seto and
   Mulgi builds. Pair these with published human examples for the varieties
   with little prose, starting with the original Kallas Lutsi material and
   a verified Mulgi archive.
