#!/usr/bin/env python3
"""Pointer block in an agent's global instruction file, between `<!-- 2brain:start -->` and `<!-- 2brain:end -->`.

The block goes at the top of the file, followed by one blank line, so removing it gives back the original
bytes. Both markers are required (a lone marker aborts instead of eating the user's text); CRLF files keep
their line endings. Used by install.sh:  pointers.py install FILE < block   |   pointers.py remove FILE
"""
from __future__ import annotations

import sys
from pathlib import Path

START = "<!-- 2brain:start -->"
END = "<!-- 2brain:end -->"


class MarkerError(ValueError):
    """Markers missing, duplicated or out of order: the file must be fixed by hand."""


def _span(lines: list[str]) -> tuple[int, int] | None:
    starts = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == START]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == END]
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        raise MarkerError(f"il faut exactement un {START} suivi d'un {END}")
    return starts[0], ends[0]


def install(text: str, block: str) -> str:
    """Refresh the block in place, or put it first when absent."""
    lines = text.splitlines(keepends=True)
    eol = "\r\n" if "\r\n" in text else "\n"
    new = [line + eol for line in (START, *block.strip("\n").splitlines(), END)]
    span = _span(lines)
    if span:
        return "".join(lines[: span[0]] + new + lines[span[1] + 1:])
    return "".join(new) + (eol + text if text else "")


def remove(text: str) -> str:
    """Drop the block (and the blank line install put after it when it is first)."""
    lines = text.splitlines(keepends=True)
    span = _span(lines)
    if not span:
        return text
    after = lines[span[1] + 1:]
    if span[0] == 0 and after and not after[0].strip("\r\n"):
        after = after[1:]
    return "".join(lines[: span[0]] + after)


def _read(path: Path) -> str:
    if not path.exists():
        return ""
    with path.open(encoding="utf-8", newline="") as fh:
        return fh.read()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:  # writes through a symlink, keeps CRLF
        fh.write(text)


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("install", "remove"):
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    path = Path(argv[2])
    before = _read(path)
    try:
        after = install(before, sys.stdin.read()) if argv[1] == "install" else remove(before)
    except MarkerError as e:
        print(f"erreur : {path} : {e} ; corrige le fichier à la main puis relance", file=sys.stderr)
        return 1
    if after == before:
        return 0
    if after or path.is_symlink():
        _write(path, after)
    else:
        path.unlink()
    print(f"pointeur {'installé' if argv[1] == 'install' else 'retiré'} : {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
