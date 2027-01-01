## Project code

The Python package, scripts, documentation, tests, and Modal app are provided
under the MIT License. See [LICENSE](LICENSE).

## Language identification model

`src/vro_mcp/langid/` contains the weights of
[south-estonian-langid](https://huggingface.co/south-estonian-nlp/south-estonian-langid)
under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).

## Dataset

The dataset (`south-estonian-mcp-data`, not part of the package) distributes a collection of licensed sources in
`south_estonian_public.db`. The SMUGRI-4 material is CC BY-NC-SA 4.0. The
full dataset is for noncommercial use. Other sources retain their own
terms. Original terms, source links, credit and changes appear
in the [source manifest](src/vro_mcp/sources-public.json) and the archive's
NOTICE. The archive bundles both applicable license texts. Wikidata
labels, titles, and item identifiers are CC0.

## South Estonian WordNet (`lewn-public.xml`)

The bundled `lewn-public.xml` (LE-WordNet `v0.1.2`) is licensed under
**CC BY 4.0** and links to **Estonian Wordnet 2.7.0** (University of Tartu,
Princeton WordNet License) and **Open English WordNet 2024 / CILI** (CC BY 4.0).

## GiellaLT and optional models

The separate `south-estonian-giellalt` repository distributes the compiled
Võro, Seto and Mulgi GiellaLT files under GPL-3.0. They are not part of the
package. [GiellaLT](https://giellalt.github.io/)

The offline query embedding model `south-estonian-nlp/south-estonian-embeddings`
(v3, fine-tuned from Voyage-4-Nano) is downloaded from Hugging Face under
Apache-2.0.
[Model card and license](https://huggingface.co/south-estonian-nlp/south-estonian-embeddings)

The offline translation model `south-estonian-nlp/vaike-vanker` is downloaded
from Hugging Face under CC BY-NC-SA 4.0 (noncommercial).
[Model card and license](https://huggingface.co/south-estonian-nlp/vaike-vanker)
