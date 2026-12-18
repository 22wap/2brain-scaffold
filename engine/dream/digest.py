"""Morning digest: the night's numbered actions, lesson reviews, quarantined notes, new check problems."""
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from adapters import notify
from config import Config
from dream import apply, gather, lessons
from dream.apply import KINDS
from notes import parse_date, parse_frontmatter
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
            if action.get("cible") == path and action.get("source") != "cycle" and not action.get("undone"):
                return f"brain dream undo {day} {action['id']}"
    return "à défaut, change son status à la main"


def _numbered(actions: list[dict]) -> list[str]:
    return [f"{a['id']}. {KINDS[a['type']]} — {a['titre']} → {a['cible']}" for a in actions]


def build(cfg: Config, day: dt.date, today: dt.date, manifest: dict) -> str | None:
    root = cfg.root
    daily = gather.daily_path(root, day)
    summary = parse_frontmatter(read(daily)).get("description") if daily.is_file() else ""
    actions = [a for a in manifest.get("actions", []) if not a.get("undone")]
    night = [a for a in actions if a.get("source") != "cycle"]
    reviews = [a for a in actions if a.get("source") == "cycle"]
    waiting = lessons.quarantined(root, "lessons") + lessons.quarantined(root, "decisions")
    left = lessons.by_state(root, today, "review")
    promoted = manifest.get("promoted") or []
    problems = manifest.get("check_new") or []
    if not (summary or actions or waiting or left or promoted or problems):
        return None
    lines = [f"{gather.WEEKDAYS[day.weekday()].capitalize()} {day:%d/%m}" + (f" : {summary}" if summary else "")]
    if night:
        lines += ["", "Appliqué cette nuit (silence = gardé) :", *_numbered(night),
                  f"Annuler : brain dream undo {day} <N|all>"]
    if reviews:
        lines += ["", "Relecture des leçons (`all` ne l'annule pas : donne le numéro) :", *_numbered(reviews)]
    if waiting:
        lines += ["", "En quarantaine (deviennent actives ou acceptées après la date, sauf annulation) :"]
        lines += [f"- {fm.get('rule') or fm.get('description') or path} (jusqu'au {fm.get('quarantine_until')}) — "
                  f"{_undo_hint(cfg, path)}" for path, fm in waiting]
    if promoted:
        lines += ["", "Sortis de quarantaine : " + ", ".join(promoted)]
    if left:
        oldest = sorted(left, key=lambda x: str(x[1].get("review_by")))[:5]
        lines += ["", f"Leçons encore à relire : {len(left)} (dont {', '.join(path for path, _ in oldest)})"]
    if problems:
        lines += ["", f"Nouveaux problèmes (brain check) : {len(problems)}", *[f"- {p}" for p in problems[:15]]]
    woven = manifest.get("weave") or {}
    if woven.get("blocks_updated") or woven.get("alias_fixed"):
        lines += ["", f"Graphe : {woven.get('blocks_updated', 0)} fiche(s) retissée(s), "
                      f"{woven.get('alias_fixed', 0)} fiche(s) aux alias corrigés."]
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
