"""Nightly dream: wait for quiet, consolidate the day with the LLM, rewrite the cards, weave, commit.
The manifest is saved after every phase, so whatever was applied stays announced and undoable."""
from __future__ import annotations

import calendar
import datetime as dt
import json
import time
from contextlib import nullcontext
from pathlib import Path

import cards
import check
from adapters import llm, notify
from config import BrainError, Config, hostname
from dream import apply, gather, quarantine, weave
from dream.apply import KINDS, one_line
from history import History, commit_cycle
from notes import parse_frontmatter, set_field, yq, ylinks
from vault import read, rel, top_notes

CHECK_STATE = "_meta/state/check.json"


def log(message: str) -> None:
    print(message, flush=True)


def text_field(value, default: str) -> str:
    """Markdown field of a model reply (a list of lines is accepted)."""
    text = "\n".join(map(str, value)) if isinstance(value, list) else str(value or "")
    return text.strip() or default


def wait_quiet(cfg: Config, hist: History, sleep=time.sleep, clock=time.time) -> float:
    """Wait until no tracked file changed for `quiet_minutes` (at most `quiet_cap_minutes`)."""
    quiet, cap = cfg.dream.quiet_minutes * 60, cfg.dream.quiet_cap_minutes * 60
    start = clock()
    while True:
        idle, waited = clock() - hist.last_change(), clock() - start
        if idle >= quiet:
            return waited
        if waited >= cap:
            log(f"toujours de l'activité après {cap // 60} min : le rêve continue")
            return waited
        pause = min(quiet - idle, cap - waited) + 1
        log(f"activité il y a {int(idle)} s : attente de {int(pause)} s")
        sleep(pause)


def run(cfg: Config, day: dt.date | None = None, force: bool = False, dry: bool = False,
        wait: bool = True) -> None:
    root = cfg.root
    if not root.is_dir():
        raise BrainError(f"cerveau introuvable : {root}")
    now = dt.datetime.now().astimezone()
    day = day or gather.default_day(now, cfg.day_start_time)
    today = now.date()
    hist = History(cfg)
    if not dry:
        if not cfg.is_history_host():
            log(f"rêve ignoré : il tourne sur {cfg.sync.history_host} (sync.history_host)")
            return
        hist.ensure()
        if wait:
            wait_quiet(cfg, hist)
    with hist.locked(timeout=600) if not dry else nullcontext():
        if not dry:
            log(commit_cycle(cfg, hist, lock=False))
        manifest = apply.load_manifest(root, day)
        if manifest.get("host") not in ("", hostname()) and not force:
            log(f"rêve du {day} déjà fait par {manifest['host']}")
            return

        def save() -> None:
            if not dry:
                apply.save_manifest(root, day, manifest)

        if not dry:
            manifest.update(host=hostname(), llm=cfg.llm.enabled, finished="")
            manifest["commit_before"] = manifest.get("commit_before") or hist.head()
            save()
        if cfg.llm.enabled:
            _dream_day(cfg, hist, day, today, manifest, force, dry, save)
            if not dry:
                try:
                    if day.weekday() == 6:
                        _consolidate(cfg, day, today, manifest, save)
                    manifest["rollups"] = manifest.get("rollups", []) + _rollups(cfg, day, today)
                except BrainError as e:  # a failed summary must not lose the night's actions
                    log(f"synthèse non écrite : {e}")
                    notify.alert(cfg, "Cerveau : synthèse du rêve en échec", f"rêve du {day} : {e}")
                save()
        else:
            log("pas de LLM configuré (llm.base_url, llm.model) : étapes déterministes seulement")
        promoted = quarantine.promote_due(root, today, dry)
        manifest["promoted"] = sorted(set(manifest.get("promoted", [])) | set(promoted))
        save()
        stats = weave.rewire(root, dry)
        manifest["weave"] = stats
        save()
        report = check.run(root)
        known = set(_check_state(root))
        manifest["check_new"] = [p for p in report.problems if p not in known]
        log(f"{'[simulation] ' if dry else ''}décisions acceptées : {len(promoted)} · "
            f"alias corrigés : {stats['alias_fixed']} · blocs auto:links : {stats['blocks_updated']}/"
            f"{stats['curated']} · problèmes brain check : {len(report.problems)} "
            f"({len(manifest['check_new'])} nouveaux)")
        if dry:
            return
        _save_check_state(root, report.problems)
        manifest["finished"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        save()
        log(commit_cycle(cfg, hist, message=f"rêve {day}", lock=False))


def _dream_day(cfg: Config, hist: History, day: dt.date, today: dt.date, manifest: dict,
               force: bool, dry: bool, save) -> None:
    root = cfg.root
    daily = gather.daily_path(root, day)
    if daily.exists() and not force:
        log(f"{rel(root, daily)} existe déjà (--force pour la refaire)")
        return
    material = gather.gather(cfg, hist, day)
    if gather.is_empty(material):
        log(f"{day} : rien de neuf dans la mémoire, pas de daily")
        return
    manifest["chat_error"] = material["chat_error"]
    if material["chat_error"]:
        log(f"conversations illisibles (sources.chat_command) : {material['chat_error']}")
    prompt = gather.daily_prompt(cfg, day, material)
    log(f"{day} : conversations {len(material['chat'])} car., {len(material['meetings'])} réunion(s), "
        f"{len(material['sessions'])} session(s), {len(material['captures'])} capture(s), "
        f"{len(material['decisions'])} décision(s), diff {len(material['diff'])} car. ; prompt {len(prompt)} car.")
    if dry:
        print(prompt)
        return
    reply, usage = llm.chat_json(cfg, prompt)

    def record(action: dict) -> None:  # saved one by one: an interruption never loses an applied action
        manifest["actions"] = manifest.get("actions", []) + [action]
        save()

    applier = apply.Applier(root, day, today, material["ids"], cfg.dream.quarantine_days)
    applied = applier.apply(reply.get("actions"), cfg.dream.max_actions, apply.next_id(manifest), record)
    daily.parent.mkdir(parents=True, exist_ok=True)
    daily.write_text(render_daily(root, day, today, reply, material, applied), encoding="utf-8")
    log(f"{rel(root, daily)} écrite : {len(applied)} action(s) appliquée(s) sur "
        f"{len(reply.get('actions') or [])} proposée(s) ; "
        f"tokens {usage['prompt_tokens']} + {usage['completion_tokens']}")


def _consolidate(cfg: Config, day: dt.date, today: dt.date, manifest: dict, save) -> None:
    """Sunday: put the cards touched during the week back in order, then shorten the hubs that grew."""
    root = cfg.root
    if any(a.get("source") == "weekly" for a in manifest.get("actions", [])):
        return
    files = [f for n in range(6, -1, -1) if (f := gather.daily_path(root, day - dt.timedelta(days=n))).is_file()]
    applier = apply.Applier(root, day, today, {f.stem for f in files}, cfg.dream.quarantine_days, source="weekly")
    done: list[dict] = []

    def record(action: dict) -> None:
        manifest["actions"] = manifest.get("actions", []) + [action]
        done.append(action)
        save()

    if files:
        dailies = "\n\n".join(f"## {f.stem}\n{read(f)}" for f in files)[:100_000]
        reply, _ = llm.chat_json(cfg, gather.weekly_prompt(cfg, dailies))
        applier.apply(reply.get("actions"), cfg.dream.max_actions, apply.next_id(manifest), record)
    for hub in top_notes(root, "projects"):
        if action := applier.tidy_hub(hub):
            record({**action, "id": apply.next_id(manifest)})
    daily = gather.daily_path(root, day)
    if done and daily.is_file():
        text = cards.replace_section(read(daily), ("## Actions appliquées",),
                                     "\n".join(_action_lines(root, manifest["actions"])))
        daily.write_text(set_field(text, "actions_applied", str(len(manifest["actions"]))), encoding="utf-8")
    log(f"consolidation de la semaine : {len(done)} action(s)")


def _action_lines(root: Path, actions: list[dict]) -> list[str]:
    lines = []
    for a in actions:
        path = root / a["cible"]
        until = parse_frontmatter(read(path)).get("quarantine_until") \
            if a["type"] == "decision" and path.is_file() else ""
        tag = f" *(quarantaine jusqu'au {until})*" if until else ""
        tag += " *(annulé)*" if a.get("undone") else ""
        lines.append(f"{a['id']}. {KINDS[a['type']]} — {a['titre']} → `{a['cible']}`{tag}")
    return lines


def _hubs(root: Path, slugs) -> list[str]:
    return [s for s in slugs or [] if isinstance(s, str) and (root / "projects" / f"{s}.md").is_file()]


def render_daily(root: Path, day: dt.date, today: dt.date, reply: dict, material: dict,
                 applied: list[dict]) -> str:
    summaries = {s.get("id"): one_line(s.get("resume")) for s in reply.get("sessions") or [] if isinstance(s, dict)}
    sessions = [f"- [[{i}]]" + (f" — {summaries[i]}" if summaries.get(i) else "") for i, _, _ in material["sessions"]]
    decisions = [f"- [[{i}]] — {d}" for i, _, d in material["decisions"]]
    decisions += [f"- [[{Path(a['cible']).stem}]] — {a['titre']} *(rêve, proposée)*"
                  for a in applied if a["type"] == "decision"]
    actions = _action_lines(root, applied)
    return "\n".join([
        "---", "type: daily", f"description: {yq(one_line(reply.get('description')) or f'Journée du {day}.')}",
        f"created: {day}", f"updated: {today}", f"projects: {ylinks(_hubs(root, reply.get('projets')))}",
        f"actions_applied: {len(applied)}", "---",
        f"# {day} — {gather.WEEKDAYS[day.weekday()]}", "",
        "Écrite par le rêve nocturne (mode opt-out) depuis les conversations, les réunions, les sessions et inbox/. "
        "Ne pas l'éditer : `brain dream undo` annule une action.", "",
        "## La vie et les gens", text_field(reply.get("vie"), "- Rien de consigné."), "",
        "## Projets", text_field(reply.get("journee"), "- Rien de notable."), "",
        "## Sessions", *(sessions or ["- Aucune."]), "",
        "## Décisions", *(decisions or ["- Aucune."]), "",
        "## Actions appliquées", *(actions or ["- Aucune."]), "",
        "## Bilan", text_field(reply.get("bilan"), "- Rien de notable."), "",
    ])


def _rollups(cfg: Config, day: dt.date, today: dt.date) -> list[str]:
    out = []
    if day.weekday() == 6:
        iso = day.isocalendar()
        out += _rollup(cfg, "weekly", f"{iso.year}-W{iso.week:02d}", day - dt.timedelta(days=6), day, today)
    if day.day == calendar.monthrange(day.year, day.month)[1]:
        out += _rollup(cfg, "monthly", f"{day:%Y-%m}", day.replace(day=1), day, today)
    return out


def _rollup(cfg: Config, kind: str, name: str, first: dt.date, last: dt.date, today: dt.date) -> list[str]:
    root = cfg.root
    path = root / "journal" / f"{last.year}" / f"{name}.md"
    days = [first + dt.timedelta(days=n) for n in range((last - first).days + 1)]
    files = [f for f in (gather.daily_path(root, d) for d in days) if f.is_file()]
    if path.exists() or not files:
        return []
    period = f"du {first} au {last}"
    dailies = "\n\n".join(f"## {f.stem}\n{read(f)}" for f in files)[:150_000]
    reply, _ = llm.chat_json(cfg, gather.rollup_prompt(
        cfg, period, "de la semaine" if kind == "weekly" else "du mois", dailies), 4000)
    path.write_text("\n".join([
        "---", f"type: {kind}", f"description: {yq(one_line(reply.get('description')) or f'Synthèse {period}.')}",
        f"created: {last}", f"updated: {today}", f"projects: {ylinks(_hubs(root, reply.get('projets')))}", "---",
        f"# {name} ({period})", "", "Dailies : " + ", ".join(f"[[{f.stem}]]" for f in files), "",
        "## La vie et les gens", text_field(reply.get("vie"), "- Rien de consigné."), "",
        "## Ce qui a avancé", text_field(reply.get("avance"), "- Rien de notable."), "",
        "## Décisions", text_field(reply.get("decisions"), "- Aucune."), "",
        "## À changer", text_field(reply.get("a_changer"), "- Rien de notable."), "",
    ]), encoding="utf-8")
    log(f"{rel(root, path)} écrite")
    return [rel(root, path)]


def _check_state(root: Path) -> list[str]:
    path = root / CHECK_STATE
    return json.loads(path.read_text(encoding="utf-8")).get("problems", []) if path.is_file() else []


def _save_check_state(root: Path, problems: list[str]) -> None:
    path = root / CHECK_STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"problems": problems}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def undo(cfg: Config, day: dt.date, targets: list[str], dry: bool = False) -> list[int]:
    root = cfg.root
    manifest = apply.load_manifest(root, day)
    if not manifest.get("actions"):
        raise BrainError(f"aucune action du rêve enregistrée pour {day}")
    ids, kept = apply.undo(root, manifest, targets, dry)
    titles = {a["id"]: f"{KINDS[a['type']]} — {a['titre']}" for a in manifest["actions"]}
    for n in ids:
        log(f"{'[simulation] ' if dry else ''}annulé #{n} : {titles[n]}")
    for note in kept:
        log(f"attention : {note}")
    if not ids:
        log("rien à annuler (numéro inconnu ou déjà annulé)")
    if dry or not ids:
        return ids
    apply.save_manifest(root, day, manifest)
    apply.mark_undone_in_daily(root, day, ids)
    weave.rewire(root)
    log(commit_cycle(cfg, History(cfg), message=f"annulation du rêve {day} : {ids}"))
    return ids


def rewire(cfg: Config, dry: bool = False) -> dict:
    stats = weave.rewire(cfg.root, dry)
    if not dry:
        log(commit_cycle(cfg, History(cfg), message="tissage du graphe"))
    return stats
