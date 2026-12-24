"""Decisions written by the dream wait as `proposed` before they count (silence = accepted)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from notes import parse_date, parse_frontmatter, set_field
from vault import read, rel, top_notes


def waiting(root: Path) -> list[tuple[str, dict]]:
    """Decisions still waiting for their quarantine to end."""
    notes = ((p, parse_frontmatter(read(p))) for p in top_notes(root, "decisions"))
    return [(rel(root, p), fm) for p, fm in notes
            if fm.get("status") == "proposed" and parse_date(fm.get("quarantine_until"))]


def until(written: dt.date, days: int) -> str:
    """Counted from the night it is written, so a late run still leaves the owner the whole delay."""
    return (written + dt.timedelta(days)).isoformat()


def promote_due(root: Path, today: dt.date, dry: bool = False) -> list[str]:
    """Quarantined decisions become accepted the day after `quarantine_until`."""
    promoted = []
    for path, fm in waiting(root):
        if today <= parse_date(fm.get("quarantine_until")):
            continue
        promoted.append(path)
        if not dry:
            p = root / path
            p.write_text(set_field(set_field(read(p), "status", "accepted"), "updated", today.isoformat()),
                         encoding="utf-8")
    return promoted
