"""Lesson lifecycle: near-duplicates, quarantine of dream-made notes, promotion, review cycle."""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from pathlib import Path

from notes import as_list, extract_links, parse_date, parse_frontmatter, set_field, sha
from vault import read, rel, top_notes, walk_md

DUPLICATE_THRESHOLD = 0.8
MAX_RETIREMENTS = 5
DATED_STEM = re.compile(r"^\d{4}-\d{2}-\d{2}")
PROMOTED_STATUS = {"lessons": "active", "decisions": "accepted"}


def tokens(rule: str) -> frozenset[str]:
    text = unicodedata.normalize("NFKD", rule).encode("ascii", "ignore").decode("ascii").lower()
    return frozenset(re.findall(r"[a-z0-9]+", text))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def all_lessons(root: Path) -> list[tuple[Path, dict]]:
    return [(p, parse_frontmatter(read(p))) for p in top_notes(root, "lessons")]


def find_duplicate(root: Path, rule: str, threshold: float = DUPLICATE_THRESHOLD) -> tuple[Path, dict] | None:
    """The lesson (any status) whose normalized `rule` shares ≥ threshold of its words (Jaccard)."""
    wanted = tokens(rule)
    for p, fm in all_lessons(root):
        if jaccard(wanted, tokens(str(fm.get("rule") or ""))) >= threshold:
            return p, fm
    return None


def state(fm: dict, today: dt.date) -> str:
    """active | review | quarantine | proposed | retired (retired also covers superseded)."""
    status = str(fm.get("status") or "")
    if status == "active":
        review_by = parse_date(fm.get("review_by"))
        return "review" if review_by and today >= review_by else "active"
    if status == "proposed":
        return "quarantine" if parse_date(fm.get("quarantine_until")) else "proposed"
    return "retired"


def by_state(root: Path, today: dt.date, wanted: str) -> list[tuple[str, dict]]:
    return [(rel(root, p), fm) for p, fm in all_lessons(root) if state(fm, today) == wanted]


def quarantined(root: Path, folder: str) -> list[tuple[str, dict]]:
    """Dream-made notes of `folder` (lessons, decisions) still waiting for their quarantine to end."""
    notes = ((p, parse_frontmatter(read(p))) for p in top_notes(root, folder))
    return [(rel(root, p), fm) for p, fm in notes
            if fm.get("status") == "proposed" and parse_date(fm.get("quarantine_until"))]


def quarantine_fields(written: dt.date, quarantine_days: int, review_days: int) -> dict[str, str]:
    """Every lesson or decision the dream writes waits `quarantine_days` as `proposed` (silence = accepted),
    counted from the night it is written, so a late run still leaves the owner the whole delay."""
    return {
        "status": "proposed",
        "quarantine_until": (written + dt.timedelta(quarantine_days)).isoformat(),
        "review_by": (written + dt.timedelta(review_days)).isoformat(),
    }


def promote_due(root: Path, today: dt.date, dry: bool = False) -> list[str]:
    """Quarantined lessons become active, quarantined decisions accepted, the day after `quarantine_until`."""
    promoted = []
    for folder, status in PROMOTED_STATUS.items():
        for p in top_notes(root, folder):
            text = read(p)
            fm = parse_frontmatter(text)
            until = parse_date(fm.get("quarantine_until"))
            if fm.get("status") == "proposed" and until and today > until:
                promoted.append(rel(root, p))
                if not dry:
                    p.write_text(set_field(set_field(text, "status", status), "updated", today.isoformat()),
                                 encoding="utf-8")
    return promoted


def _citations(root: Path, slugs: set[str]) -> dict[str, dt.date]:
    """Latest date at which each slug is linked from a session or the journal."""
    latest: dict[str, dt.date] = {}
    for folder in ("raw/sessions", "journal"):
        for p in walk_md(root / folder):
            text = read(p)
            hits = extract_links(text) & slugs
            if not hits:
                continue
            when = (parse_date(p.stem[:10]) if DATED_STEM.match(p.stem) else None) \
                or parse_date(parse_frontmatter(text).get("created"))
            if when:
                for slug in hits:
                    latest[slug] = max(latest.get(slug, when), when)
    return latest


def review_cycle(root: Path, today: dt.date, review_days: int, start_id: int,
                 retired_before: int = 0, dry: bool = False) -> list[dict]:
    """Lessons whose `review_by` has come: cited since `last_validated` or embedded somewhere → extended;
    otherwise retired, at most MAX_RETIREMENTS per dream day. Returns undoable `revue` actions."""
    due = [(p, fm) for p, fm in all_lessons(root) if state(fm, today) == "review"]
    cited = _citations(root, {p.stem for p, _ in due}) if due else {}
    records: list[dict] = []
    retired = retired_before
    for p, fm in due:
        since = parse_date(fm.get("last_validated")) or parse_date(fm.get("created")) or dt.date.min
        when, embedded = cited.get(p.stem), as_list(fm.get("embedded_in"))
        if (when and when > since) or embedded:
            why = f"citée le {when}" if when and when > since else f"intégrée dans {', '.join(embedded)}"
            changes = {"review_by": (today + dt.timedelta(review_days)).isoformat(),
                       "last_validated": today.isoformat(), "updated": today.isoformat()}
            verdict, title = "extend", f"prolongée ({why}) : {p.stem}"
        elif retired < MAX_RETIREMENTS:
            retired += 1
            changes = {"status": "retired", "updated": today.isoformat()}
            verdict, title = "retire", f"retirée (ni citée ni intégrée depuis le {since}) : {p.stem}"
        else:
            continue
        record = {"type": "revue", "titre": title, "cible": rel(root, p), "preuves": [], "confiance": "high",
                  "source": "cycle", "review": verdict, "id": start_id + len(records), "undone": False, "ops": []}
        if not dry:
            before = read(p)
            after = before
            for key, value in changes.items():
                after = set_field(after, key, value)
            p.write_text(after, encoding="utf-8")
            record["ops"] = [{"op": "modify", "path": rel(root, p), "before": before, "after_sha": sha(after),
                              "line": ""}]
        records.append(record)
    return records
