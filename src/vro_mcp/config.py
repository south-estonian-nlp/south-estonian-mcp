from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]


def _default_data_dir() -> Path:
    env_dir = os.getenv("VRO_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    repo_data = REPO_ROOT / "data"
    if repo_data.is_dir():
        return repo_data
    return Path.home() / ".cache" / "south-estonian-mcp"


def _default_resources_dir() -> Path:
    pkg_res = PACKAGE_ROOT / "resources"
    if pkg_res.is_dir():
        return pkg_res
    return REPO_ROOT / "resources"


def _path_from_env(name: str, default: Path) -> Path:
    value = os.getenv(name)
    return Path(value).expanduser() if value else default


def _str_from_env(name: str, default: str) -> str:
    return os.getenv(name, default)


@dataclass(frozen=True)
class Settings:
    south_estonian_db: Path
    models_dir: Path
    resources_dir: Path
    rules_dir: Path
    neurotolge_base_url: str
    analyzer_cmd: str
    generator_cmd: str
    speller_cmd: str
    grammar_cmd: str
    giella_share_dir: Path | None = None
    wordnet_xml: Path | None = None


def load_settings() -> Settings:
    data_dir = _default_data_dir()
    giella_bin = REPO_ROOT / "tools" / "giella" / "bin"
    return Settings(
        south_estonian_db=_path_from_env("VRO_SOUTH_ESTONIAN_DB", data_dir / "south_estonian_public.db"),
        models_dir=_path_from_env("VRO_MODELS_DIR", REPO_ROOT / "models" if (REPO_ROOT / "models").is_dir() else data_dir / "models"),
        resources_dir=_path_from_env("VRO_RESOURCES_DIR", _default_resources_dir()),
        rules_dir=_path_from_env("VRO_RULES_DIR", PACKAGE_ROOT / "rules"),
        neurotolge_base_url=_str_from_env(
            "VRO_NEUROTOLGE_BASE_URL",
            "https://api.tartunlp.ai/translation/v2",
        ),
        analyzer_cmd=_str_from_env("VRO_ANALYZER_CMD", str(giella_bin / "analyze-vro")),
        generator_cmd=_str_from_env("VRO_GENERATOR_CMD", str(giella_bin / "generate-vro")),
        speller_cmd=_str_from_env("VRO_SPELLER_CMD", str(giella_bin / "spellcheck-vro")),
        grammar_cmd=_str_from_env("VRO_GRAMMAR_CMD", str(giella_bin / "grammar-check-vro")),
        giella_share_dir=_path_from_env("VRO_GIELLA_SHARE_DIR", data_dir / "giella-share"),
        wordnet_xml=_path_from_env("VRO_WORDNET_XML", data_dir / "lewn-public.xml"),
    )
