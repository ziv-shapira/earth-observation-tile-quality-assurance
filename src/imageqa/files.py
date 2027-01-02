"""Files and folders that every use case reads and writes in the same way."""

import hashlib
import json
from itertools import count
from pathlib import Path


class BatchError(RuntimeError):
    """The batch cannot start."""


def sha256(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def check_folders(source: Path, out: Path) -> None:
    """Stop if there is no input, or if old results would be mixed with new ones."""
    if not source.is_dir():
        raise BatchError(f"input folder not found: {source}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise BatchError(f"output must be a new or empty folder: {out}")


def unused_folder(folder: Path) -> Path:
    """The folder itself if it is new or empty, otherwise folder-2, folder-3 and so on."""
    for number in count(1):
        candidate = folder if number == 1 else folder.with_name(f"{folder.name}-{number}")
        if not candidate.exists() or (candidate.is_dir() and not any(candidate.iterdir())):
            return candidate
