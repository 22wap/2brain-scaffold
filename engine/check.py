"""`brain check`: frontmatter, naming, duplicate keys and slugs, links, cards without a summary."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import cards
from notes import DATE_RE, duplicate_keys, is_slug, link_target, parse_frontmatter, raw_links, slugify
from session import valid_path
from vault import REPAIR_DIRS, all_names, alias_map, read, read_head, rel, top_notes, walk_md

SLUG_DIRS = {"decisions", "projects", "entities", "notes", "sources", "maps"}
REQUIRED = ("type", "description", "created")


@dataclass
class Report:
    problems: list[str] = field(default_factory=list)
    pending: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    def add(self, path: str, message: str) -> None:
        self.problems.append(f"{path} : {message}")


def optional_frontmatter(parts: list[str]) -> bool:
    """Originals, deliverable bundles and quick captures (inbox/, archived in raw/inbox/) may skip frontmatter."""
    return (
        parts[:2] in (["raw", "docs"], ["raw", "inbox"], ["profile", "reports"])
        or (parts[0] == "projects" and len(parts) > 2)
        or (parts[0] == "inbox" and len(parts) == 2)
    )


def template_descriptions(root: Path) -> set[str]:
    return {
        str(parse_frontmatter(read_head(p)).get("description") or "")
        for p in top_notes(root, "_meta/templates")
    } - {""}


def run(root: Path) -> Report:
    report = Report()
    names = all_names(root)
    aliases = alias_map(root, names)
    placeholders = template_descriptions(root)
    stems: dict[str, list[str]] = defaultdict(list)
    for p in walk_md(root):
        path = rel(root, p)
        parts = path.split("/")
        if parts[0] == "_meta" or path == "index.md":
            continue
        text = read(p)
        optional = optional_frontmatter(parts)
        if not optional:
            stems[p.stem].append(path)
            _check_note(report, path, parts, text, placeholders)
        if parts[0] != "raw":
            _check_links(report, path, text, names, aliases)
    for path, message in cards.problems(root):
        report.add(path, message)
    for stem, paths in sorted(stems.items()):
        if len(paths) > 1:
            report.add(", ".join(paths), f"slug en double « {stem} » (un nom de fichier doit être unique)")
    return report


def _check_note(report: Report, path: str, parts: list[str], text: str, placeholders: set[str]) -> None:
    fm = parse_frontmatter(text)
    if not fm:
        report.add(path, "pas de frontmatter")
        return
    for key in REQUIRED:
        if not fm.get(key):
            report.add(path, f"champ `{key}` manquant")
    for key in ("created", "updated"):
        if fm.get(key) and not DATE_RE.match(str(fm[key])):
            report.add(path, f"`{key}` doit être une date AAAA-MM-JJ")
    if fm.get("description") in placeholders:
        report.add(path, "description non remplie (texte du gabarit)")
    repaired = parts[0] in REPAIR_DIRS and len(parts) == 2
    for key in duplicate_keys(text):
        fix = "réparée par `brain commit`" if repaired else "à corriger à la main"
        report.add(path, f"clé de frontmatter en double `{key}` ({fix})")
    if parts[:2] == ["raw", "sessions"] and not valid_path(path):
        report.add(path, "nom de session invalide (raw/sessions/AAAA/MM/AAAA-MM-JJ-HHMM-<machine>-<agent>.md)")
    if parts[0] in SLUG_DIRS and len(parts) == 2 and not is_slug(parts[1][:-3]):
        report.add(path, "nom de fichier hors convention (slug ASCII en minuscules-avec-tirets)")


def _check_links(report: Report, path: str, text: str, names: set[str], aliases: dict[str, str]) -> None:
    for raw in raw_links(text):
        target = link_target(raw)
        if not target or target in names:
            continue
        if "/" in raw.strip():
            report.add(path, f"lien cassé [[{raw.strip()}]] (fichier absent)")
        elif slugify(target) in aliases:
            report.add(path, f"lien vers un alias [[{target}]] → [[{aliases[slugify(target)]}]] "
                             "(corrigé par `brain dream rewire`)")
        elif is_slug(target):
            report.pending[target].add(path)
        else:
            report.add(path, f"lien cassé [[{target}]] (aucune note de ce nom ; utiliser le slug)")


def format_report(report: Report) -> str:
    lines = [f"Problèmes : {len(report.problems)}" if report.problems else "Aucun problème."]
    lines += [f"- {p}" for p in report.problems]
    if report.pending:
        lines += ["", f"Notes pas encore écrites (liens autorisés) : {len(report.pending)}"]
        for slug, sources in sorted(report.pending.items()):
            shown = sorted(sources)
            more = f" (+{len(shown) - 3})" if len(shown) > 3 else ""
            lines.append(f"- [[{slug}]] ← {', '.join(shown[:3])}{more}")
    return "\n".join(lines)
