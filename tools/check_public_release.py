"""Fail if a commercial EDA product name appears in anything that would be published.

Usage:
    python tools/check_public_release.py             # tracked + new files in the working tree
    python tools/check_public_release.py --history   # every blob in every commit, plus commit messages

Names are stored as truncated SHA-256 so this file does not itself contain them. To add one:
    python -c "import hashlib,sys; print(hashlib.sha256(sys.argv[1].lower().encode()).hexdigest()[:16])" NAME
Binary files (video, images) are not scanned; check those by eye.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BLOCKED = frozenset(
    """
    063de0773639dd9f 0a1bab7945d5c6a3 0c706679d12b6123 0cd12e4e1f9d9bbb 0e1bda8f8ad956ee
    0e364c206974b5d9 11b4e8389f1e31cd 169f46a63be458ab 2552a9843c49f92b 261b152862d1d614
    3881aab32a631173 446be308664e1964 45912563c57ec49a 4ea4cb6f9519fcd4 4f6b9e1c24d93d9a
    5103ab0c8da53429 67f243f232822793 697584b32beba43d 699949a69f87ff18 6abc3aeda6b5e957
    788eb2efc52660fe 85f697115c7a2a87 898fff1ef3e3778c 91205f1e50924b9f 921bcc89bf6d54bd
    9ce47cc185f54e5a 9d8f770f1fa56083 a65b860abebb1c79 aa300fb004a5d73d beee0ad977b0b47e
    c0d60f0d38c50318 c4d906d388971717 c6a1a953ad8d46f5 db87f26b104e7544 e83d30aee3b0427d
    e9efcdc81fe315f2 f562e3c126d4ac7a f5b406629f5384ed f6394ea3200371c8 f9251cff2e2f1a17
    fb19c3c0500b10ed fc446e39afe85642 fee6fd0cc1707a18
    """.split()
)
WORD = re.compile(r"[A-Za-z0-9]+")
CAMEL = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


@lru_cache(maxsize=None)
def _blocked(word: str) -> bool:
    word = word.lower()
    return any(hashlib.sha256(w.encode()).hexdigest()[:16] in BLOCKED for w in {word, word.rstrip("0123456789")})


def find_names(text: str) -> list[tuple[int, str]]:
    """Return (line number, matched word) for every blocked name."""
    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        words = WORD.findall(line)
        candidates = [*words, *(p for w in words for p in CAMEL.findall(w)), *(a + b for a, b in zip(words, words[1:]))]
        hits += [(lineno, w) for w in dict.fromkeys(candidates) if _blocked(w)]
    return hits


def _git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO_ROOT), *args], check=True, capture_output=True).stdout


def _scan(label: str, data: bytes) -> list[str]:
    found = [f"{label}: {w} (file name)" for _, w in find_names(label)]
    if b"\0" not in data[:8000]:
        found += [f"{label}:{n}: {w}" for n, w in find_names(data.decode("utf-8", "replace"))]
    return found


def scan_tree() -> list[str]:
    paths = _git("ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")
    files = [p for p in dict.fromkeys(paths) if p and (REPO_ROOT / p).is_file()]
    return [hit for p in files for hit in _scan(p, (REPO_ROOT / p).read_bytes())]


def scan_history() -> list[str]:
    found: list[str] = []
    for sha in _git("rev-list", "--all").decode().split():
        found += [f"{sha[:7]} message:{n}: {w}" for n, w in find_names(_git("log", "-1", "--format=%B", sha).decode())]
    for line in _git("rev-list", "--all", "--objects").decode().splitlines():
        sha, _, path = line.partition(" ")
        if path and _git("cat-file", "-t", sha).strip() == b"blob":
            found += [f"{sha[:7]} {hit}" for hit in _scan(path, _git("cat-file", "blob", sha))]
    return found


if __name__ == "__main__":
    results = scan_history() if "--history" in sys.argv[1:] else scan_tree()
    print("\n".join(results) if results else "clean")
    sys.exit(1 if results else 0)
