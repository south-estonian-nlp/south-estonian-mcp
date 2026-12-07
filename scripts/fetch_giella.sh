#!/usr/bin/env sh
# Download the prebuilt experimental GiellaLT v3.2 runtime artifacts (Võro, Seto, Mulgi)
# from Hugging Face (`south-estonian-nlp/south-estonian-models`) into `data/giella-share/`.
# Falls back to curl if `hf` CLI is not installed.
set -eu

HF_REPO="${VRO_GIELLA_HF_REPO:-south-estonian-nlp/south-estonian-models}"
HF_REV="${VRO_GIELLA_HF_REVISION:-giella-v3.2}"
BASE_URL="https://huggingface.co/$HF_REPO/resolve/$HF_REV/giella"

cd "$(dirname "$0")/.."
mkdir -p data/giella-share/giella/vro data/giella-share/giella/seto data/giella-share/giella/mulgi data/giella-share/voikko/3

fetch_file() {
    rel="$1"
    dest="$2"
    url="$BASE_URL/$rel"
    echo "Fetching $rel -> $dest"
    if [ -n "${HF_TOKEN:-}" ]; then
        curl -fLsS -H "Authorization: Bearer $HF_TOKEN" "$url" -o "$dest"
    else
        curl -fLsS "$url" -o "$dest"
    fi
}

for lang in vro seto mulgi; do
    for fst in analyser-gt-norm.hfstol analyser-gt-desc.hfstol generator-gt-norm.hfstol; do
        fetch_file "$lang/$fst" "data/giella-share/giella/$lang/$fst"
    done
    fetch_file "$lang/$lang.zhfst" "data/giella-share/voikko/3/$lang.zhfst"
done

# Optional Võro hyphenator
fetch_file "vro/hyphenator-gt-desc.hfstol" "data/giella-share/giella/vro/hyphenator-gt-desc.hfstol" || true

echo "Done. data/giella-share/ populated from $HF_REPO@$HF_REV."
