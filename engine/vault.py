"""Vault-level scanning: walk notes, resolve names and aliases, copy the template, repair merges."""
from __future__ import annotations

import datetime as dt
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

from notes import as_list, parse_frontmatter, render, repair_duplicate_keys, slugify, yq

CURATED_DIRS = ("projects", "entities", "notes", "maps")
ALIAS_DIRS = (*CURATED_DIRS, "profile")
# merge=union folders (.gitattributes) plus the notes whose status the dream rewrites.
REPAIR_DIRS = (*CURATED_DIRS, "profile", "lessons", "decisions")


def walk(root: Path, suffix: str = "") -> Iterator[Path]:
    """Files of the vault in sorted order, skipping hidden directories (.git, .obsidian, .trash…)."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.endswith(suffix) and not name.startswith("."):
                yield Path(dirpath) / name


def walk_md(root: Path) -> Iterator[Path]:
    return walk(root, ".md")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def read_head(path: Path, size: int = 16384) -> str:
    with path.open(encoding="utf-8", errors="replace") as fh:
        return fh.read(size)


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def all_names(root: Path) -> set[str]:
    """Every name a wiki link may resolve to: file stems and full file names."""
    names: set[str] = set()
    for p in walk(root):
        names.add(p.name)
        if p.suffix == ".md":
            names.add(p.stem)
    return names


def top_notes(root: Path, folder: str) -> list[Path]:
    base = root / folder
    return sorted(base.glob("*.md")) if base.is_dir() else []


def curated(root: Path) -> dict[str, Path]:
    """slug → path for hubs, entities, notes and maps (the woven part of the graph)."""
    return {p.stem: p for d in CURATED_DIRS for p in top_notes(root, d)}


def alias_map(root: Path, names: set[str] | None = None) -> dict[str, str]:
    """slugified alias → canonical slug; aliases that are real file names are ignored."""
    names = all_names(root) if names is None else names
    amap: dict[str, str] = {}
    for folder in ALIAS_DIRS:
        for p in top_notes(root, folder):
            for alias in as_list(parse_frontmatter(read_head(p)).get("aliases")):
                s = slugify(alias)
                if s and s != p.stem and s not in names and s not in amap:
                    amap[s] = p.stem
    return amap


def repair_frontmatter(root: Path) -> list[str]:
    """Fix duplicate frontmatter keys left by union merges; returns the repaired paths."""
    fixed = []
    for folder in REPAIR_DIRS:
        for p in top_notes(root, folder):
            text = read(p)
            new = repair_duplicate_keys(text)
            if new != text:
                p.write_text(new, encoding="utf-8")
                fixed.append(rel(root, p))
    return fixed


def is_empty_dir(path: Path) -> bool:
    return path.is_dir() and not any(path.iterdir())


def contract_home(path: Path) -> str:
    home = Path(os.path.expanduser("~"))
    try:
        return "~/" + path.relative_to(home).as_posix()
    except ValueError:
        return str(path)


def copy_template(template: Path, dest: Path, owner: str, today: dt.date | None = None) -> None:
    """Copy the empty brain into `dest` (absent or empty) and fill {{owner}}, {{owner_yaml}} (escaped for a
    double-quoted YAML string), {{date}} and {{brain_dir}} outside `_meta/` (note templates keep theirs)."""
    if dest.exists() and not is_empty_dir(dest):
        raise FileExistsError(dest)
    shutil.copytree(template, dest, dirs_exist_ok=True)
    name = " ".join((owner or "Propriétaire").split())
    values = {
        "owner": name,
        "owner_yaml": yq(name)[1:-1],
        "date": (today or dt.date.today()).isoformat(),
        "brain_dir": yq(contract_home(dest))[1:-1],
    }
    for p in walk_md(dest):
        if rel(dest, p).startswith("_meta/"):
            continue
        text = read(p)
        new = render(text, values)
        if new != text:
            p.write_text(new, encoding="utf-8")
