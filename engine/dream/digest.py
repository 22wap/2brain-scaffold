"""Morning digest: the night's numbered actions grouped by card, quarantined decisions, new check problems."""
from __future__ import annotations

import datetime as dt
import re
import time
from pathlib import Path

import cards
from adapters import notify
from config import Config
from dream import apply, gather, quarantine
from dream.apply import KINDS
from notes import LINK_RE, parse_date, parse_frontmatter
from vault import read

SEND_WAIT_MINUTES = 120


def wait_for_dream(root: Path, day: dt.date, minutes: float, sleep=time.sleep, clock=time.monotonic) -> dict:
    """A catch-up start (launchd, machine waking up) can fire the digest before the dream ends:
    wait for the day's manifest to be marked finished, at most `minutes`."""
    deadline = clock() + minutes * 60
    while True:
        manifest = apply.load_manifest(root, day)
        if manifest.get("finished") or clock() >= deadline:
            return manifest
        sleep(30)


def _undo_hint(cfg: Config, path: str) -> str:
    """`brain dream undo <day> <N>` for the latest dream action that wrote this note."""
    manifests = sorted((cfg.root / apply.STATE_DIR).glob("*.json"), reverse=True)[:60]
    for manifest in manifests:
        day = parse_date(manifest.stem)
        if day is None:
            continue
        for action in apply.load_manifest(cfg.root, day).get("actions", []):
            if action.get("cible") == path and not action.get("undone"):
                return f"brain dream undo {day} {action['id']}"
    return "à défaut, change son status à la main"


def by_card(root: Path, actions: list[dict]) -> list[str]:
    """The night's actions grouped by card: people first, then the owner, projects, the rest."""
    groups: dict[tuple[int, str], list[str]] = {}
    for a in actions:
        path = root / a["cible"]
        text = read(path) if path.is_file() else ""
        folder = a["cible"].split("/")[0]
        rank = 1 if folder == "profile" else 0 if cards.is_person(text) else 2 if folder == "projects" else 3
        title = re.search(r"^# (.+)$", text, re.M)
        name = "Toi" if rank == 1 else title.group(1) if title and rank < 3 else "Divers"
        what = f"{KINDS[a['type']]} — {a['titre']}"
        if a["type"] == "fait" and rank < 3 and a.get("apercu"):
            what = LINK_RE.sub(lambda m: (m.group(3) or "").lstrip("\\|") or m.group(1), a["apercu"])
            what = what if len(what) <= 180 else what[:177].rstrip() + "…"
        groups.setdefault((rank, name), []).append(f"{a['id']}. {what}")
    return [line for (_, name), items in sorted(groups.items()) for line in ("", name, *items)]


def build(cfg: Config, day: dt.date, today: dt.date, manifest: dict) -> str | None:
    root = cfg.root
    daily = gather.daily_path(root, day)
    summary = parse_frontmatter(read(daily)).get("description") if daily.is_file() else ""
    actions = [a for a in manifest.get("actions", []) if not a.get("undone")]
    waiting = quarantine.waiting(root)
    promoted = manifest.get("promoted") or []
    problems = manifest.get("check_new") or []
    chat_error = manifest.get("chat_error")
    interrupted = bool(manifest.get("host")) and not manifest.get("finished")
    if not (summary or actions or waiting or promoted or problems or chat_error or interrupted):
        return None
    lines = [f"{gather.WEEKDAYS[day.weekday()].capitalize()} {day:%d/%m}" + (f" : {summary}" if summary else "")]
    if interrupted:
        lines += ["", "Attention : le rêve s'est arrêté avant la fin."]
    if chat_error:
        lines += ["", f"Attention : conversations illisibles ({chat_error})"]
    if actions:
        lines += [*by_card(root, actions), "", f"Silence = gardé. Annuler : brain dream undo {day} <N|all>"]
    if waiting:
        lines += ["", "Décisions en quarantaine (acceptées après la date, sauf annulation) :"]
        lines += [f"- {fm.get('description') or path} (jusqu'au {fm.get('quarantine_until')}) — "
                  f"{_undo_hint(cfg, path)}" for path, fm in waiting]
    if promoted:
        lines += ["", "Décisions acceptées : " + ", ".join(promoted)]
    if problems:
        lines += ["", f"Nouveaux problèmes (brain check) : {len(problems)}", *[f"- {p}" for p in problems[:15]]]
    return "\n".join(lines)


def send(cfg: Config, day: dt.date, dry: bool = False, wait: bool = True) -> str:
    if not dry and not cfg.is_history_host():
        return f"digest ignoré : il part de {cfg.sync.history_host} (sync.history_host)"
    manifest = wait_for_dream(cfg.root, day, SEND_WAIT_MINUTES) if wait and not dry \
        else apply.load_manifest(cfg.root, day)
    message = build(cfg, day, dt.date.today(), manifest)
    if message is None:
        return f"rien à signaler pour le {day}"
    if dry:
        print(message)
        return "simulation : rien envoyé"
    return notify.send(cfg, f"Cerveau — rêve du {day}", message)
