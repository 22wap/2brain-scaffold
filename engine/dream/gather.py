"""Collect a day's material (history + vault) and build the dream prompts."""
from __future__ import annotations

import datetime as dt
import os
import subprocess
from fnmatch import fnmatch
from pathlib import Path

import cards
from config import Config
from history import EMPTY_TREE, History
from notes import as_list, parse_frontmatter, render, strip_auto_block
from session import stamp
from vault import curated, read, read_head, rel, top_notes, walk_md

PROMPTS = Path(__file__).resolve().parent / "prompts"
WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
# The material lists sessions, captures and decisions itself; meetings and cards are shown whole.
DIFF_EXCLUDES = ["raw/**", "index.md", "journal/**", "inbox/**", "_meta/**", "lessons/**", "decisions/**",
                 "projects/*/*/**", "projects/*/*-historique.md", "**/*.pdf"]
MAX_FILE = 12_000
MAX_DIFF = 8_000
MAX_CHAT = 40_000
MAX_MEETINGS = 90_000
MAX_CARD = 8_000
MAX_CARDS = 90_000
MAX_MATERIAL = 260_000
CHAT_TIMEOUT = 120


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


def chat_log(command: str, day: dt.date, start: dt.datetime, end: dt.datetime) -> tuple[str, str]:
    """(conversations of the day, error) from `sources.chat_command`, which prints them on stdout."""
    if not command:
        return "", ""
    env = {**os.environ, "BRAIN_DAY": str(day), "BRAIN_SINCE": start.isoformat(), "BRAIN_UNTIL": end.isoformat()}
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, env=env, timeout=CHAT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "", f"délai dépassé ({CHAT_TIMEOUT} s)"
    if res.returncode != 0:
        return "", (res.stderr or res.stdout).strip()[-300:] or f"code {res.returncode}"
    return res.stdout.strip()[-MAX_CHAT:], ""


def gather(cfg: Config, hist: History, day: dt.date) -> dict:
    """Conversations, meetings added in the window, sessions and captures by the time in their name (else by the
    commit that added them), decisions, and the truncated diff of the other notes."""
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
    chat, chat_error = chat_log(cfg.sources.chat_command, day, start, end)
    meetings, budget = [], MAX_MEETINGS
    # Minutes before transcripts: denser.
    for path in sorted(filter(cards.is_meeting, changes), key=lambda x: ("transcri" in x.lower(), x)):
        if added(path) and (root / path).is_file() and budget > 0:
            text = clip(read(root / path), budget)
            budget -= len(text)
            meetings.append((Path(path).stem, path, text))
    decisions = []
    for path in sorted(changes):
        if fnmatch(path, "decisions/[!.]*.md") and path.count("/") == 1 and added(path) and (root / path).is_file():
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
        "day": day, "chat": chat, "chat_error": chat_error, "meetings": meetings, "sessions": sessions, "captures": captures, "decisions": decisions,
        "diff_stat": diff_stat, "diff": diff,
        # The daily sums the conversations up: it is their evidence.
        "ids": {item[0] for item in sessions + captures + decisions + meetings} | ({str(day)} if chat else set()),
    }


def is_empty(material: dict) -> bool:
    return not (material["chat"] or material["meetings"] or material["sessions"] or material["captures"] or material["decisions"] or material["diff"])


def material_text(m: dict) -> str:
    parts = [f"## Conversations avec l'assistant (preuve : {m['day']})\n{m['chat']}"] if m["chat"] else []
    for title, items in (("Réunions et appels", m["meetings"]), ("Captures (inbox/)", m["captures"]),
                         ("Sessions des agents (raw/sessions)", m["sessions"])):
        if items:
            parts.append(f"## {title}\n" + "\n".join(f"### {ident}\n{text}" for ident, _, text in items))
    if m["decisions"]:
        parts.append("## Décisions écrites ce jour\n" + "\n".join(f"- {i} : {d}" for i, _, d in m["decisions"]))
    if m["diff"]:
        parts.append(f"## Autres changements du cerveau (git diff)\n{m['diff_stat']}\n{m['diff']}")
    return clip("\n\n".join(parts), MAX_MATERIAL)


def relevant_cards(root: Path, material: str) -> str:
    """The profile and every person, company or project named in the material, people first: the model must see
    what is already known before it writes."""
    hay, scored = cards.fold(material), []
    for p in curated(root).values():
        text = read(p)
        person = cards.is_person(text)
        if p.parent.name != "projects" and not person and parse_frontmatter(text).get("kind") != "company":
            continue
        hits = len(cards.name_regex(cards.names(p, text)).findall(hay))
        if hits:
            scored.append((not person, -hits, rel(root, p), text))
    shown = [(rel(root, p), read(p)) for p in top_notes(root, "profile")]
    shown += [(path, text) for _, _, path, text in sorted(scored)]
    out, budget = [], MAX_CARDS
    for path, text in shown:
        text = clip(strip_auto_block(text), MAX_CARD)
        if len(text) <= budget:
            budget -= len(text)
            out.append(f'<fiche chemin="{path}">\n{text}</fiche>')
    return "\n\n".join(out)


def known(root: Path) -> dict[str, str]:
    """Map of the brain for the prompts: people and projects described, the rest by name."""
    people, projects, others = [], [], []
    for p in (*top_notes(root, "entities"), *top_notes(root, "projects")):
        fm = parse_frontmatter(read_head(p))
        aliases = as_list(fm.get("aliases"))
        line = f"- {rel(root, p)}" + (f" (alias : {', '.join(aliases)})" if aliases else "") \
            + f" : {fm.get('description') or ''}"
        if p.parent.name == "projects":
            projects.append(line)
        elif fm.get("kind") == "person":
            people.append(line)
        else:
            others.append(f"{p.stem} [{fm.get('kind') or '?'}]")
    decisions = [p.stem for p in top_notes(root, "decisions")
                 if parse_frontmatter(read_head(p)).get("status") in ("accepted", "proposed")][-40:]
    return {
        "people": "\n".join(people) or "(aucune)", "projects": "\n".join(projects) or "(aucun)",
        "entities": ", ".join(others) or "(aucune)", "decisions": ", ".join(decisions) or "(aucune)",
        "notes": ", ".join(p.stem for p in top_notes(root, "notes")) or "(aucune)",
    }


def _prompt(cfg: Config, name: str, values: dict) -> str:
    load = lambda file: (PROMPTS / file).read_text(encoding="utf-8")
    owner = cfg.owner or "son propriétaire"
    if "cards" in values:
        values = {**known(cfg.root), "rules": render(load("rules.md"), {"owner": owner}).strip(), **values}
    return render(load(name), {"owner": owner, "max_actions": cfg.dream.max_actions, **values})


def daily_prompt(cfg: Config, day: dt.date, material: dict) -> str:
    text = material_text(material)
    return _prompt(cfg, "daily.md", {
        "weekday": WEEKDAYS[day.weekday()], "day": day.isoformat(), "quarantine_days": cfg.dream.quarantine_days,
        "cards": relevant_cards(cfg.root, text), "material": text,
    })


def weekly_prompt(cfg: Config, dailies: str) -> str:
    return _prompt(cfg, "weekly.md", {"cards": relevant_cards(cfg.root, dailies), "dailies": dailies})


def rollup_prompt(cfg: Config, period: str, name: str, dailies: str) -> str:
    return _prompt(cfg, "rollup.md", {"period": period, "name": name, "dailies": dailies})
