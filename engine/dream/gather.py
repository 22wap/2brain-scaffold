"""Collect a day's material (history + vault) and build the dream prompts."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from config import Config
from dream.weave import format_health, graph_health
from history import EMPTY_TREE, History
from notes import as_list, parse_frontmatter, render
from session import stamp
from vault import read, read_head, rel, top_notes, walk_md

PROMPTS = Path(__file__).resolve().parent / "prompts"
WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
# The material lists sessions, captures and decisions itself; lessons and decisions are mostly the dream's own.
DIFF_EXCLUDES = ["raw/**", "index.md", "journal/**", "inbox/**", "_meta/**", "lessons/**", "decisions/**",
                 "**/*.pdf"]
MAX_FILE = 12_000
MAX_DIFF = 30_000
MAX_MATERIAL = 200_000


def window(day: dt.date, day_start: dt.time) -> tuple[dt.datetime, dt.datetime]:
    """Day D = [D day_start, D+1 day_start[ in local time."""
    start = dt.datetime.combine(day, day_start).astimezone()
    end = dt.datetime.combine(day + dt.timedelta(days=1), day_start).astimezone()
    return start, end


def default_day(now: dt.datetime, day_start: dt.time) -> dt.date:
    """The last complete day window before `now`."""
    return (now - dt.timedelta(hours=day_start.hour, minutes=day_start.minute)).date() - dt.timedelta(days=1)


def daily_path(root: Path, day: dt.date) -> Path:
    return root / "journal" / f"{day.year}" / f"{day}.md"


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "\n[… tronqué]"


def gather(cfg: Config, hist: History, day: dt.date) -> dict:
    """Sessions and captures by the time in their name (else by the commit that added them),
    decisions added in the window, and the truncated diff of the other notes."""
    root = cfg.root
    start, end = window(day, cfg.day_start_time)
    changes = hist.changes(start, end) if hist.exists() else {}
    added = lambda path: "A" in changes.get(path, ())

    def in_window(p: Path) -> bool:
        when = stamp(p.stem)
        return start <= when.astimezone() < end if when else added(rel(root, p))

    episodes = lambda paths: [(p.stem, rel(root, p), clip(read(p), MAX_FILE)) for p in paths if in_window(p)]
    sessions = episodes(walk_md(root / "raw" / "sessions"))
    captures = episodes(top_notes(root, "inbox"))
    decisions = []
    for path in sorted(changes):
        if path.startswith("decisions/") and path.count("/") == 1 and added(path) and (root / path).is_file():
            fm = parse_frontmatter(read_head(root / path))
            if fm.get("auto_applied") != "true":  # the dream's own decisions are never evidence
                decisions.append((Path(path).stem, path, str(fm.get("description") or "")))
    diff_stat = diff = ""
    if hist.has_commits():
        base, head = hist.commit_before(start), hist.commit_before(end)
        if head != EMPTY_TREE and base != head:
            diff_stat = hist.diff(base, head, DIFF_EXCLUDES, stat=True)
            diff = clip(hist.diff(base, head, DIFF_EXCLUDES), MAX_DIFF)
    return {
        "day": day, "sessions": sessions, "captures": captures, "decisions": decisions,
        "diff_stat": diff_stat, "diff": diff,
        "ids": {item[0] for item in sessions + captures + decisions},
    }


def is_empty(material: dict) -> bool:
    return not (material["sessions"] or material["captures"] or material["decisions"] or material["diff"])


def material_text(m: dict) -> str:
    parts = []
    for title, items in (("Sessions des agents (raw/sessions)", m["sessions"]), ("Captures (inbox/)", m["captures"])):
        if items:
            parts.append(f"## {title}\n" + "\n".join(f"### {ident}\n{text}" for ident, _, text in items))
    if m["decisions"]:
        parts.append("## Décisions écrites ce jour\n" + "\n".join(f"- {i} : {d}" for i, _, d in m["decisions"]))
    if m["diff"]:
        parts.append(f"## Autres changements du cerveau (git diff)\n{m['diff_stat']}\n{m['diff']}")
    return clip("\n\n".join(parts), MAX_MATERIAL)


def known(root: Path) -> dict:
    """Canonical map of the brain for the prompt: slugs with aliases, notes, maps, decisions, lessons."""
    def listing(folder: str, aliases: bool = False, kind: bool = False, desc: bool = False) -> list[str]:
        out = []
        for p in top_notes(root, folder):
            fm = parse_frontmatter(read_head(p))
            item = p.stem + (f" [{fm['kind']}]" if kind and fm.get("kind") else "")
            if aliases and as_list(fm.get("aliases")):
                item += f" (alias : {', '.join(as_list(fm.get('aliases')))})"
            out.append(f"- {item} : {fm.get('description') or ''}" if desc else item)
        return out

    decisions = [f"{p.stem} [{parse_frontmatter(read_head(p)).get('status') or '?'}]"
                 for p in top_notes(root, "decisions")[-40:]]
    lessons = []
    for p in top_notes(root, "lessons"):
        fm = parse_frontmatter(read_head(p))
        if fm.get("status") in ("active", "proposed") and len(lessons) < 300:
            lessons.append(f"- {p.stem} [{fm['status']}] : {fm.get('rule') or fm.get('description') or ''}")
    return {
        "projects": listing("projects", aliases=True), "entities": listing("entities", aliases=True, kind=True),
        "notes": listing("notes", kind=True, desc=True), "maps": listing("maps", desc=True),
        "decisions": decisions, "lessons": lessons, "health": format_health(graph_health(root)),
    }


def daily_prompt(cfg: Config, day: dt.date, material: dict, k: dict) -> str:
    return render((PROMPTS / "daily.md").read_text(encoding="utf-8"), {
        "owner": cfg.owner or "son propriétaire", "weekday": WEEKDAYS[day.weekday()], "day": day.isoformat(),
        "max_actions": cfg.dream.max_actions, "quarantine_days": cfg.dream.quarantine_days,
        "projects": ", ".join(k["projects"]) or "(aucun)", "entities": ", ".join(k["entities"]) or "(aucune)",
        "notes": "\n".join(k["notes"]) or "(aucune)", "maps": "\n".join(k["maps"]) or "(aucune)",
        "decisions": ", ".join(k["decisions"]) or "(aucune)", "lessons": "\n".join(k["lessons"]) or "(aucune)",
        "health": k["health"], "material": material_text(material),
    })


def rollup_prompt(cfg: Config, period: str, name: str, dailies: str) -> str:
    return render((PROMPTS / "rollup.md").read_text(encoding="utf-8"), {
        "owner": cfg.owner or "son propriétaire", "period": period, "name": name, "dailies": dailies,
    })
