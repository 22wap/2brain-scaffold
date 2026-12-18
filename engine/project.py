"""cwd → project resolution from hub frontmatter (`cwd:` globs, `remote:` substrings)."""
from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from notes import as_list, parse_frontmatter
from vault import read_head, top_notes

GLOB_CHARS = "*?["


@dataclass
class Rule:
    slug: str
    cwd: list[str]
    remote: list[str]


def load_rules(root: Path) -> list[Rule]:
    rules = []
    for hub in top_notes(root, "projects"):
        fm = parse_frontmatter(read_head(hub))
        cwd, remote = as_list(fm.get("cwd")), as_list(fm.get("remote"))
        if cwd or remote:
            rules.append(Rule(hub.stem, cwd, remote))
    return rules


def expand_pattern(pattern: str) -> str:
    p = os.path.expandvars(os.path.expanduser(pattern.strip()))
    return p.rstrip("/") or "/"


def literal_prefix(pattern: str) -> int:
    return min((i for i, c in enumerate(pattern) if c in GLOB_CHARS), default=len(pattern))


def _prefix_match(pattern: list[str], parts: list[str]) -> bool:
    if not pattern:
        return True
    if pattern[0] == "**":
        return any(_prefix_match(pattern[1:], parts[i:]) for i in range(len(parts) + 1))
    return bool(parts) and fnmatchcase(parts[0], pattern[0]) and _prefix_match(pattern[1:], parts[1:])


def matches(pattern: str, path: str) -> bool:
    """The directory itself or anything below it; globs work per path segment
    (`*` never crosses `/`, a `**` segment spans any number of folders)."""
    return _prefix_match([s for s in pattern.split("/") if s], [s for s in path.split("/") if s])


def remote_matches(pattern: str, url: str) -> bool:
    """Normalized `pattern` equals `url`, or is a whole leading or trailing part of it
    (`github.com/moi` and `moi/app` match `github.com/moi/app`, never `github.com/moi/app-tools`)."""
    return url == pattern or url.startswith(pattern + "/") or url.endswith("/" + pattern)


def normalize_remote(url: str) -> str:
    """`git@github.com:Me/Repo.git` and `https://github.com/me/repo` → `github.com/me/repo`."""
    u = url.strip().lower()
    u = re.sub(r"^[a-z][a-z0-9+.-]*://", "", u)
    u = re.sub(r"^[^@/]+@", "", u)
    u = re.sub(r"^([^/:]+):\d+/", r"\1/", u)
    u = re.sub(r"^([^/:]+):", r"\1/", u)
    return u.removesuffix("/").removesuffix(".git").rstrip("/")


def git_remote(path: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", path, "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def resolve(root: Path, path: str | os.PathLike, rules: list[Rule] | None = None,
            remote_of: Callable[[str], str] = git_remote) -> str | None:
    """Project slug for `path`: the `cwd` glob with the longest literal prefix wins,
    otherwise the most precise `remote` matching the git origin URL."""
    rules = load_rules(root) if rules is None else rules
    target = os.path.abspath(os.path.expanduser(str(path)))
    candidates = {target, os.path.realpath(target)}
    scored = []
    for rule in rules:
        for raw in rule.cwd:
            pattern = expand_pattern(raw)
            if os.path.isabs(pattern) and any(matches(pattern, c) for c in candidates):
                exact = literal_prefix(pattern) == len(pattern)
                scored.append((-literal_prefix(pattern), not exact, -len(pattern), rule.slug))
    if scored:
        return min(scored)[3]
    if not any(rule.remote for rule in rules):
        return None
    folder = target if os.path.isdir(target) else os.path.dirname(target)
    url = normalize_remote(remote_of(folder))
    if not url:
        return None
    # Most precise first: a pattern reaching the repository name (equal or suffix) beats an owner prefix,
    # then the longest pattern wins.
    hits = [
        (url == n or url.endswith("/" + n), len(n), rule.slug)
        for rule in rules for r in rule.remote
        if (n := normalize_remote(r)) and remote_matches(n, url)
    ]
    return max(hits, key=lambda h: (h[0], h[1]))[2] if hits else None
