"""Download the dataset, GiellaLT files and optional models: `south-estonian-mcp setup`."""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from .config import Settings, load_settings
from .giella import _binary
from .public_data import verify_public_data
from .south_estonian_wordnet import SouthEstonianWordNet

HUB = "https://huggingface.co"
DATA_REPO = os.getenv("VRO_DATA_HF_REPO", "south-estonian-nlp/south-estonian-mcp-data")
DATA_REVISION = os.getenv("VRO_DATA_REV", "v1.3.0")
GIELLA_REPO = os.getenv("VRO_GIELLA_HF_REPO", "south-estonian-nlp/south-estonian-giellalt")
GIELLA_REVISION = os.getenv("VRO_GIELLA_HF_REVISION", "giella-v3.8.1")
MT_REPO, MT_REVISION = "south-estonian-nlp/vaike-vanker", "9c29f103be58f4cac51e88401433d23609f97ccf"
MT_MARKER = ".mt-release"  # which revision the installed model is
SEMANTIC_REPO, SEMANTIC_REVISION = (
    "south-estonian-nlp/south-estonian-embeddings",
    "f4fb50f8a6f48e0850981cf30da510d02776c702",
)

_DATA_FILES = ("south_estonian_public.db", "lewn-public.xml", "LICENSE", "NOTICE", "LICENSE-NC-SA")
_MT_FILES = ("config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json", "model.safetensors")
_SEMANTIC_FILES = (
    "1_Pooling/config.json", "LICENSE", "NOTICE", "config.json", "config_sentence_transformers.json",
    "merges.txt", "modeling_qwen3_bidirectional.py", "modules.json", "sentence_bert_config.json", "tokenizer.json",
    "tokenizer_config.json", "vocab.json", "model.safetensors",
)


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _download(url: str, target: Path) -> None:
    """Fetch `url`; `target` only appears once the whole file has arrived."""
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "south-estonian-mcp"})
    if token := os.getenv("HF_TOKEN"):
        # Not a normal header: urllib must not repeat it to the storage host after a redirect.
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    part = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(request, timeout=60) as response, part.open("wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            _say(f"  {target.name}" + (f" ({total / 1e6:.0f} MB)" if total > 1e6 else ""))
            shutil.copyfileobj(response, out, 1 << 20)
        if total and part.stat().st_size != total:
            raise OSError(f"{target.name}: received {part.stat().st_size} of {total} bytes")
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def install_data(settings: Settings, edition: str, archive: Path | None = None) -> None:
    folder = settings.south_estonian_db.parent
    folder.mkdir(parents=True, exist_ok=True)
    _say(f"Dataset ({edition}) -> {folder}")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".setup-") as name:
        staging = Path(name)
        if archive is None:
            archive = staging / "vro-data.tar.xz"
            _download(f"{HUB}/datasets/{DATA_REPO}/resolve/{DATA_REVISION}/{edition}/vro-data.tar.xz", archive)
        _say("  unpacking and checking")
        with tarfile.open(archive, "r:xz") as tar:
            for member in tar:
                if member.isfile() and member.name.removeprefix("./") in _DATA_FILES:
                    tar.extract(member, staging, filter="data")
        verify_public_data(staging / "south_estonian_public.db")
        (folder / "LICENSE-NC-SA").unlink(missing_ok=True)
        for file in _DATA_FILES:
            if (staging / file).is_file():
                target = settings.south_estonian_db if file == "south_estonian_public.db" else folder / file
                os.replace(staging / file, target)
    _say("  indexing WordNet")
    SouthEstonianWordNet(folder / "lewn-public.xml").ensure_index()


def install_giella(settings: Settings) -> None:
    share = settings.giella_share_dir
    assert share is not None
    _say(f"GiellaLT files (GPL-3.0) -> {share}")
    base = f"{HUB}/{GIELLA_REPO}/resolve/{GIELLA_REVISION}/giella"
    for lang in ("vro", "seto", "mulgi"):
        for file in ("analyser-gt-desc.hfstol", "generator-gt-norm.hfstol", "hyphenator-gt-desc.hfstol"):
            _download(f"{base}/{lang}/{file}", share / "giella" / lang / file)
        _download(f"{base}/{lang}/{lang}.zhfst", share / "voikko" / "3" / f"{lang}.zhfst")
    if _binary("divvun-checker"):  # the only program that can read .zcheck archives
        for lang in ("vro", "seto", "mulgi"):
            _download(f"{base}/{lang}/{lang}.zcheck", share / "voikko" / "4" / f"{lang}.zcheck")
    else:
        _say("  skipping native grammar checkers (.zcheck, ~102 MB): divvun-checker is not installed. The FST rule fallback works without it")
    (share / ".giella-release").write_text(GIELLA_REVISION + "\n")


def _require(extra: str, *modules: str) -> None:
    missing = [module for module in modules if importlib.util.find_spec(module) is None]
    if missing:
        raise SystemExit(f"Missing {', '.join(missing)}. First run: pip install 'south-estonian-mcp[{extra}]'")


def install_mt(settings: Settings, source: Path | None = None) -> None:
    """Fetch Väike Vanker (418M, ~1 GB, CC BY-NC-SA 4.0 noncommercial) and make its faster CPU copy."""
    _require("local-mt", "torch", "transformers", "tokenizers", "safetensors", "ctranslate2")
    from .runners.local_mt import convert_for_cpu

    folder = settings.models_dir / "vaike_vanker"
    folder.mkdir(parents=True, exist_ok=True)
    _say(f"Translation model — Väike Vanker (CC BY-NC-SA 4.0, noncommercial) -> {folder}")
    base = f"{HUB}/{MT_REPO}/resolve/{MT_REVISION}"
    if source is not None:
        for file in _MT_FILES:
            shutil.copyfile(source / file, folder / file)
    else:
        for file in _MT_FILES:
            _download(f"{base}/{file}", folder / file)
    _say("  preparing the CPU version")
    (folder / MT_MARKER).unlink(missing_ok=True)
    convert_for_cpu(folder)
    (folder / MT_MARKER).write_text(MT_REVISION + "\n")


def _mt_marker(settings: Settings) -> Path:
    """The fast CPU copy, or a name that does not exist when it was made from another release of the model."""
    folder = settings.models_dir / "vaike_vanker"
    release = folder / MT_MARKER
    current = release.exists() and release.read_text().strip() == MT_REVISION
    return folder / "ct2-int8" / "model.bin" if current else folder / ".not-installed"


def install_semantic(settings: Settings) -> None:
    _require("semantic", "torch", "sentence_transformers")
    folder = settings.models_dir / "south_estonian_embeddings"
    _say(f"South Estonian embedding model v3 (Apache-2.0) -> {folder}")
    for file in _SEMANTIC_FILES:
        _download(f"{HUB}/{SEMANTIC_REPO}/resolve/{SEMANTIC_REVISION}/{file}", folder / file)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="south-estonian-mcp setup",
        description="Download what the tools need. Without options: the dataset and the GiellaLT files.",
    )
    parser.add_argument("--data", action="store_true", help="dictionaries, corpus and WordNet (0.7 GB download, 2.6 GB on disk)")
    parser.add_argument("--giella", action="store_true", help="morphology and spelling for Võro, Seto and Mulgi (GPL-3.0)")
    parser.add_argument("--mt", action="store_true", help="offline translation model (Väike Vanker, ~1 GB download; CC BY-NC-SA 4.0 noncommercial; needs the local-mt extra)")
    parser.add_argument("--semantic", action="store_true", help="model for search by meaning (0.7 GB; needs the semantic extra)")
    parser.add_argument(
        "--edition", choices=("open", "research"), default=os.getenv("VRO_DATA_EDITION", "research"),
        help="research (default) adds website text of unknown licence; both are for noncommercial use",
    )
    parser.add_argument("--force", action="store_true", help="download again even when the files exist")
    options = parser.parse_args(argv)
    if not (options.data or options.giella or options.mt or options.semantic):
        options.data = options.giella = True

    settings = load_settings()
    share = settings.giella_share_dir
    assert share is not None
    # Also run again for a new release, and for someone who installed divvun-checker after the first setup.
    giella_marker = share / ".giella-release"
    outdated = not giella_marker.exists() or giella_marker.read_text().strip() != GIELLA_REVISION
    missing_zcheck = _binary("divvun-checker") and any(
        not (share / "voikko" / "4" / f"{lang}.zcheck").exists() for lang in ("vro", "seto", "mulgi")
    )
    if outdated or missing_zcheck:
        giella_marker = share / ".not-installed"
    steps = (
        (options.data, settings.south_estonian_db, lambda: install_data(settings, options.edition)),
        (options.giella, giella_marker, lambda: install_giella(settings)),
        (options.mt, _mt_marker(settings), lambda: install_mt(settings)),
        (options.semantic, settings.models_dir / "south_estonian_embeddings" / "model.safetensors", lambda: install_semantic(settings)),
    )
    try:
        for wanted, marker, install in steps:
            if wanted and marker.exists() and not options.force:
                _say(f"Already installed: {marker} (--force downloads it again)")
            elif wanted:
                install()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise SystemExit(f"Setup failed: {exc}") from exc
    _say("Done. Check with: south-estonian-mcp check")
