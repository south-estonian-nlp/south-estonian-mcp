"""Offline local Väike Vanker (M2M100 418M) translator runner."""
from __future__ import annotations

import os
import re
import shutil
import threading
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any


MAX_TOKENS = 256
CPU_MODEL = "ct2-int8"  # written by convert_for_cpu, inside the model folder
VALID_MT_LANGUAGES = {"vro", "vro_q", "seto", "mulgi", "et", "en", "fi"}
OPTIONAL_MT_LANGUAGES = {"vro_q"}  # Võro with the word-final q, only in models trained for it
ALIASES = {
    "voru": "vro",
    "võro": "vro",
    "võru": "vro",
    "vor": "vro",
    "setu": "seto",
    "mulk": "mulgi",
    "est": "et",
    "estonian": "et",
    "eesti": "et",
    "eng": "en",
    "english": "en",
    "inglise": "en",
    "fin": "fi",
    "finnish": "fi",
    "soome": "fi",
}
_QUOTES = str.maketrans({
    **dict.fromkeys("“„”«»‟", '"'),
    **dict.fromkeys("‘‚‛ˀʔ", "'"),
    **dict.fromkeys("⌈⌉⌊⌋\u00ad\u200b\ufeff", ""),
})
_STUCK = re.compile(r"(.{1,12}?)\1{9,}")
_MARKS = (
    (re.compile(r"[`ˋ]"), ""),
    (re.compile(r"\s*\((?:\.|\.\.\.)\)"), ""),
    (re.compile(r"\s*=\s*"), " "),
    (re.compile(r"(?<=[^\W\d_])\+(?=[^\W\d_])"), ""),
    (re.compile(r"(?<=[bdfghjklmnprstvzšž])(['´’])(?=[bdfghjklmnprstvzšž]\1)", re.IGNORECASE), ""),
)
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÕÄÖÜŠŽ\"'(])")


def normalize_mt_lang(code: str) -> str:
    key = code.strip().lower()
    norm = ALIASES.get(key, key)
    if norm not in VALID_MT_LANGUAGES:
        raise ValueError(
            f"Unsupported MT language: {code!r}. "
            "Supported: vro, vro_q, seto, mulgi, et, en, fi."
        )
    return norm


def _sent_tokenize(text: str) -> list[str]:
    parts = [p.strip() for p in _SENT_SPLIT.split(text.strip()) if p.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _frame(piece: str) -> tuple[str, bool, bool]:
    if len(piece.split()) < 3:
        return piece, False, False
    capital, stop = piece[0].islower(), piece[-1].isalnum()
    return (piece[0].upper() + piece[1:] if capital else piece) + "." * stop, capital, stop


def _unframe(text: str, capital: bool, stop: bool) -> str:
    if stop and text.endswith(".") and not text.endswith(".."):
        text = text[:-1].rstrip()
    return text[0].lower() + text[1:] if capital and text and not text[1:2].isupper() else text


def _plain(output: str, text: str) -> str:
    for mark, plain in _MARKS:
        if not mark.search(text):
            output = mark.sub(plain, output)
    return " ".join(output.split())


def _repeats(output: str, text: str) -> bool:
    def most(value: str) -> int:
        words = value.split()
        return max(Counter(tuple(words[i:i + 6]) for i in range(len(words) - 5)).values(), default=0)
    return most(output) > max(3, most(text) + 1) or bool(_STUCK.search(output) and not _STUCK.search(text))


def _pack(text: str, limit: int, count: Callable[[str], int]) -> list[str]:
    pieces: list[str] = []
    for sentence in _sent_tokenize(text):
        parts = [sentence]
        while count(parts[-1]) > limit:
            words = parts[-1].split()
            if len(words) == 1:
                half = len(words[0]) // 2
                parts[-1:] = [words[0][:half], words[0][half:]]
                if count(parts[-2]) > limit:
                    raise ValueError("The text has a word that is too long to translate.")
                continue
            low, high = 1, len(words)
            while high - low > 1:
                middle = (low + high) // 2
                low, high = (middle, high) if count(" ".join(words[:middle])) <= limit else (low, middle)
            parts[-1:] = [" ".join(words[:low]), " ".join(words[low:])]
        for part in parts:
            if pieces and count(f"{pieces[-1]} {part}") <= limit:
                pieces[-1] += f" {part}"
            else:
                pieces.append(part)
    return pieces


def convert_for_cpu(model_dir: Path) -> None:
    """Write the CTranslate2 int8 copy, which is several times faster than PyTorch on a CPU."""
    from ctranslate2.converters import TransformersConverter

    part = model_dir / f"{CPU_MODEL}.part"
    TransformersConverter(str(model_dir)).convert(str(part), quantization="int8", force=True)
    shutil.rmtree(model_dir / CPU_MODEL, ignore_errors=True)
    os.replace(part, model_dir / CPU_MODEL)


class VaikeVankerMTRunner:
    """Thread-safe lazy offline loader for models/vaike_vanker."""

    def __init__(self, model_dir: str | Path, *, device: str = "auto",
                 max_tokens: int = MAX_TOKENS, batch_size: int = 8) -> None:
        self.model_dir = Path(model_dir)
        self.requested_device = device
        self.max_tokens = max_tokens
        self.batch_size = batch_size
        self._lock = threading.Lock()
        self._net: tuple[Any, Any, Any, dict[str, int], str] | None = None

    def _ensure_loaded(self) -> tuple[Any, Any, Any, dict[str, int], str]:
        if self._net is not None:
            return self._net
        with self._lock:
            if self._net is not None:
                return self._net
            if not (self.model_dir / "model.safetensors").exists() or not (self.model_dir / "tokenizer.json").exists():
                raise FileNotFoundError(
                    f"Local Väike Vanker model not found at {self.model_dir}. "
                    "Run `south-estonian-mcp setup --mt` first."
                )
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

            import torch
            from tokenizers import Tokenizer

            device = self.requested_device
            if device == "auto":
                device = (
                    "mps"
                    if torch.backends.mps.is_available()
                    else ("cuda" if torch.cuda.is_available() else "cpu")
                )

            tokenizer = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
            tokenizer.no_padding()
            tokenizer.no_truncation()

            langs = {lang: tokenizer.token_to_id(f"__{lang}__") for lang in VALID_MT_LANGUAGES}
            langs = {lang: tid for lang, tid in langs.items() if tid is not None or lang not in OPTIONAL_MT_LANGUAGES}
            if any(tid is None for tid in langs.values()):
                raise RuntimeError(f"Tokenizer at {self.model_dir} is missing required language tokens.")

            langs = {k: int(v) for k, v in langs.items()}
            if device == "cpu" and (self.model_dir / CPU_MODEL / "model.bin").exists():
                import ctranslate2

                # PyTorch and CTranslate2 may see one OpenMP thread in a container, so the count is set here.
                model = ctranslate2.Translator(
                    str(self.model_dir / CPU_MODEL), device="cpu", compute_type="int8",
                    intra_threads=min(4, os.cpu_count() or 1),
                )
                self._net = (None, tokenizer, model, langs, device)
                return self._net

            from transformers import M2M100ForConditionalGeneration

            dtype = torch.float32 if device == "cpu" else torch.float16
            model = M2M100ForConditionalGeneration.from_pretrained(
                str(self.model_dir), local_files_only=True, dtype=dtype
            ).to(device)
            model.eval()

            self._net = (torch, tokenizer, model, langs, device)
            return self._net

    def _ids(self, tokenizer: Any, text: str) -> list[int]:
        return tokenizer.encode(text, add_special_tokens=False).ids

    def _generate(self, pieces: list[str], source: str, target: str) -> list[tuple[str, bool]]:
        torch, tokenizer, model, langs, device = self._ensure_loaded()
        end, pad, special = 2, 1, {0, 1, 2, *langs.values()}
        ids = [self._ids(tokenizer, piece) for piece in pieces]
        found: list[tuple[str, bool]] = [("", True)] * len(pieces)
        order = sorted(range(len(ids)), key=lambda i: -len(ids[i]))
        for at in range(0, len(order), self.batch_size):
            batch = order[at:at + self.batch_size]
            width = len(ids[batch[0]]) + 2
            limit = width * 3 // 2 + 40
            if torch is None:
                name = tokenizer.id_to_token
                results = model.translate_batch(
                    [[name(t) for t in (langs[source], *ids[i], end)] for i in batch],
                    target_prefix=[[name(langs[target])]] * len(batch),
                    beam_size=1,
                    max_decoding_length=limit,
                    return_end_token=True,
                )
                # The same layout as PyTorch rows: start, language, text, end.
                rows = [[end, *map(tokenizer.token_to_id, result.hypotheses[0])] for result in results]
            else:
                x = torch.tensor(
                    [[langs[source], *ids[i], end] + [pad] * (width - len(ids[i]) - 2) for i in batch],
                    device=device,
                )
                with torch.inference_mode():
                    rows = model.generate(
                        input_ids=x,
                        attention_mask=x.ne(pad).long(),
                        num_beams=1,
                        do_sample=False,
                        forced_bos_token_id=langs[target],
                        max_new_tokens=limit,
                    ).tolist()
            for i, row in zip(batch, rows):
                text = tokenizer.decode([t for t in row if t not in special], skip_special_tokens=False)
                text = text.replace(" \u0301", "´")
                text = " ".join(text.replace("<unk>", " ").split())
                found[i] = text, not text or end not in row[2:] or _repeats(text, pieces[i])
        return found

    def _translate_pieces(self, pieces: list[str], source: str, target: str, depth: int = 0) -> list[str]:
        out: list[str] = []
        for piece, (text, bad) in zip(pieces, self._generate(pieces, source, target)):
            sentences = _sent_tokenize(piece) if bad and depth < 4 else []
            if len(sentences) > 1:
                half = len(sentences) // 2
                text = " ".join(self._translate_pieces(
                    [" ".join(sentences[:half]), " ".join(sentences[half:])],
                    source, target, depth + 1,
                ))
            out.append(text)
        return out

    def translate(self, text: str, source_lang: str, target_lang: str) -> dict[str, Any]:
        src = normalize_mt_lang(source_lang)
        tgt = normalize_mt_lang(target_lang)
        if src.removesuffix("_q") == tgt.removesuffix("_q"):
            raise ValueError(f"Source and target language must differ (got {src!r} and {tgt!r}).")

        stripped = text.strip()
        if not stripped:
            return {
                "source_lang": src,
                "target_lang": tgt,
                "model": "south-estonian-nlp/vaike-vanker",
                "backend": "local_vaike_vanker",
                "translated_text": "",
            }

        _, tokenizer, _, langs, _ = self._ensure_loaded()
        for lang in (src, tgt):
            if lang not in langs:
                raise ValueError(f"The installed model does not know {lang!r}. Use 'vro'.")
        cleaned = re.sub(r"\[(?:---|\.\.\.)\]", " ", stripped).translate(_QUOTES)
        lines = [" ".join(line.split()) for line in cleaned.splitlines()]
        packed = [_pack(line, self.max_tokens, lambda s: len(self._ids(tokenizer, s))) if line else [] for line in lines]
        pieces = [piece for line in packed for piece in line]

        with self._lock:
            if tgt in ("et", "en", "fi"):
                done = iter(self._translate_pieces(pieces, src, tgt))
            else:
                frames = [_frame(piece) for piece in pieces]
                found = self._translate_pieces([piece for piece, _, _ in frames], src, tgt)
                done = iter([
                    _plain(_unframe(out, capital, stop), piece)
                    for out, (_, capital, stop), piece in zip(found, frames, pieces)
                ])
        translated = "\n".join(" ".join(next(done) for _ in line) for line in packed).strip("\n")

        return {
            "source_lang": src,
            "target_lang": tgt,
            "model": "south-estonian-nlp/vaike-vanker",
            "backend": "local_vaike_vanker",
            "translated_text": translated,
        }
