"""Session episodes: `raw/sessions/YYYY/MM/YYYY-MM-DD-HHMM-<host>-<agent>.md`."""
from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path

from config import BrainError, hostname
from notes import render, set_field, slugify, yq
from project import resolve
from vault import alias_map, read

NAME_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})-([a-z0-9]+(?:-[a-z0-9]+)+)$")
STAMP_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})(?:-|$)")


def stamp(stem: str) -> dt.datetime | None:
    """Local time encoded at the start of a session or capture file name."""
    m = STAMP_RE.match(stem)
    if not m:
        return None
    try:
        return dt.datetime(*map(int, m.groups()))
    except ValueError:
        return None


def valid_path(rel: str) -> bool:
    """`raw/sessions/YYYY/MM/YYYY-MM-DD-HHMM-<host>-<agent>.md` with matching folders and a real date."""
    parts = rel.split("/")
    if len(parts) != 5 or parts[:2] != ["raw", "sessions"] or not parts[4].endswith(".md"):
        return False
    m = NAME_RE.match(parts[4][:-3])
    return bool(m and stamp(parts[4][:-3]) and parts[2] == m.group(1) and parts[3] == m.group(2))


def session_path(root: Path, now: dt.datetime, host: str, agent: str) -> Path:
    stem = f"{now:%Y-%m-%d-%H%M}-{slugify(host) or 'machine'}-{slugify(agent)}"
    folder = root / "raw" / "sessions" / f"{now:%Y}" / f"{now:%m}"
    path, n = folder / f"{stem}.md", 2
    while path.exists():
        path, n = folder / f"{stem}-{n}.md", n + 1
    return path


def new_session(root: Path, agent: str, project: str | None = None, title: str = "",
                now: dt.datetime | None = None, host: str | None = None, cwd: str | None = None) -> Path:
    """Create a session file from `_meta/templates/session.md` and return its path."""
    agent_slug = slugify(agent)
    if not agent_slug:
        raise BrainError("--agent est obligatoire (ex. claude, codex, gemini, omp)")
    now = now or dt.datetime.now()
    host = slugify(host or hostname()) or "machine"
    cwd = cwd or os.getcwd()
    if project is None:
        project = resolve(root, cwd) or ""
    else:
        slug = slugify(project)
        project = alias_map(root).get(slug, slug)
    template = root / "_meta" / "templates" / "session.md"
    if not template.is_file():
        raise BrainError(f"gabarit introuvable : {template}")
    text = render(read(template), {
        "date": f"{now:%Y-%m-%d}", "time": f"{now:%H:%M}", "host": host,
        "agent": agent_slug, "title": title.strip() or "session",
    })
    if project:
        text = set_field(text, "project", f'"[[{project}]]"')
    text = set_field(text, "cwd", yq(cwd))
    while True:  # another agent may take the same name between the check and the creation
        path = session_path(root, now, host, agent_slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as fh:
                fh.write(text)
            return path
        except FileExistsError:
            continue
