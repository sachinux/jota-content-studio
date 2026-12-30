"""Derive format names from Formats.md. Nothing is hard-coded."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .config import CONTEXT_DIR

_ITEM = re.compile(r"(\d{2})\s+([^|]+?)\s*(?:\||$)")


@lru_cache(maxsize=8)
def _load(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if " \u2014 " not in line or "|" not in line:
            continue
        # skip "Awareness — 15, 16, ..." route lines (no pipes) handled by the | check
        body = line.split(" \u2014 ", 1)[1]
        for fid, name in _ITEM.findall(body):
            out[fid] = name.strip()
    return out


def load_formats(context_dir: Path | None = None) -> dict[str, str]:
    path = (context_dir or CONTEXT_DIR) / "Formats.md"
    formats = _load(str(path))
    if sorted(formats) != [f"{i:02d}" for i in range(1, 51)]:
        raise RuntimeError("Formats.md must define exactly formats 01 to 50.")
    return formats
