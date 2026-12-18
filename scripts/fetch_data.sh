#!/usr/bin/env sh
# Download the South Estonian MCP SQLite dataset + LE-WordNet from Hugging Face
# (`south-estonian-nlp/south-estonian-mcp-data`) and extract into `data/`.
#
# Editions (`VRO_DATA_EDITION`):
#   research (default) - Full non-commercial & research bundle (SMUGRI-4 CC BY-NC-SA 4.0
#                        + captured website/blog text + LE-WordNet v0.2.0 + full vectors).
#   open               - Strictly openly licensed bundle (CC BY-SA 4.0 / CC BY 4.0 / PD
#                        + LE-WordNet v0.2.0 + full vectors; no NC or website scrapes).
set -eu

HF_REPO="${VRO_DATA_HF_REPO:-south-estonian-nlp/south-estonian-mcp-data}"
EDITION="${VRO_DATA_EDITION:-research}"
HF_REV="${VRO_DATA_REV:-v7}"
ASSET="vro-data.tar.xz"
URL="https://huggingface.co/datasets/$HF_REPO/resolve/$HF_REV/$EDITION/$ASSET"

case "$EDITION" in
    open|research) ;;
    *)
        echo "Error: VRO_DATA_EDITION must be 'open' or 'research' (got '$EDITION')" >&2
        exit 1
        ;;
esac

cd "$(dirname "$0")/.."
mkdir -p data

tmp="$(mktemp)"
staging="$(mktemp -d data/.public-dataset.XXXXXX)"
trap 'rm -f "$tmp"; rm -rf "$staging"' EXIT

echo "Fetching $EDITION/$ASSET from hf://datasets/$HF_REPO@$HF_REV ..."
if [ -n "${HF_TOKEN:-}" ]; then
    curl -fL -H "Authorization: Bearer $HF_TOKEN" "$URL" -o "$tmp"
else
    curl -fL "$URL" -o "$tmp"
fi

tar xJf "$tmp" -C "$staging"
python3 src/vro_mcp/public_data.py "$staging/south_estonian_public.db"

rm -f data/LICENSE-NC-SA
for f in south_estonian_public.db lewn-public.xml LICENSE NOTICE LICENSE-NC-SA; do
    if [ -f "$staging/$f" ]; then
        mv "$staging/$f" "data/$f"
    fi
done

ls -lh data/south_estonian_public.db data/lewn-public.xml 2>/dev/null || ls -lh data/south_estonian_public.db
