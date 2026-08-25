"""Minimal .env file support so credentials never have to live in the shell history."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Union


def load_env_file(path: Union[str, Path] = ".env", override: bool = False) -> int:
    """Load KEY=VALUE lines from a file into os.environ.

    Blank lines and lines starting with "#" are ignored. Values may be wrapped
    in single or double quotes. Variables that already exist in the
    environment are left untouched unless override is True. Returns the
    number of variables that were set. A missing file is not an error.
    """
    file_path = Path(path)
    if not file_path.is_file():
        return 0

    loaded = 0
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if not key or (key in os.environ and not override):
            continue
        os.environ[key] = value
        loaded += 1
    return loaded
