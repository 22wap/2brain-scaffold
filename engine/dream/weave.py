"""Deterministic graph weaving: alias links → canonical slugs, `<!-- auto:links -->` blocks, health."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from dream.lessons import all_lessons
from notes import (AUTO_END, AUTO_HEADING, AUTO_START, extract_links, link_slug, link_target,
                   parse_frontmatter, rewrite_links, slugify, strip_auto_block)
from vault import alias_map, all_names, curated, read, rel, top_notes, walk_md

ALIAS_FIX_DIRS = ("projects", "entities", "notes", "maps", "journal", "decisions")
DAILY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_stable(text: str) -> bool:
    return parse_frontmatter(text).get("status") == "stable"


def fix_alias_links(root: Path, amap: dict[str, str], names: set[str], dry: bool = False) -> int:
    """`[[alias]]` → `[[canonical|alias]]`: only link targets change, never the prose."""
    if not amap:
        return 0

    def repl(m: re.Match) -> str:
        target = link_target(m.group(1))
        canon = amap.get(slugify(target))
        if not canon or target in names:
            return m.group(0)
        anchor, label = m.group(2) or "", m.group(3)
        if not label:
            line_start = m.string.rfind("\n", 0, m.start()) + 1
            in_table = m.string[line_start:m.start()].lstrip().startswith("|")
            label = ("\\|" if in_table else "|") + target
        return f"[[{canon}{anchor}{label}]]"

    touched = 0
    for folder in ALIAS_FIX_DIRS:
        files = top_notes(root, folder) if folder == "projects" else list(walk_md(root / folder))
        for p in files:
            text = read(p)
            if is_stable(text):
                continue
            new = rewrite_links(text, repl)
            if new != text:
                touched += 1
                if not dry:
                    p.write_text(new, encoding="utf-8")
    return touched


def _indexes(root: Path, cur: dict[str, Path]) -> dict:
    stems = set(cur)
    idx = {k: defaultdict(list) for k in ("dailies", "sessions", "decisions", "lessons", "hub_lessons", "inbound")}
    doc_freq: Counter = Counter()
    pair_freq: Counter = Counter()

    def scan(files: list[Path], key: str, window: int) -> None:
        for n, f in enumerate(files):
            hits = sorted(extract_links(read(f)) & stems)
            for h in hits:
                idx[key][h].append(f.stem)
            if n < window:
                doc_freq.update(hits)
                pair_freq.update((a, b) for i, a in enumerate(hits) for b in hits[i + 1:])

    newest = lambda files: sorted(files, key=lambda p: p.stem, reverse=True)
    scan(newest(p for p in walk_md(root / "journal") if DAILY_RE.match(p.stem)), "dailies", 30)
    scan(newest(walk_md(root / "raw" / "sessions")), "sessions", 40)
    idx["proposed"] = set()
    for p in newest(top_notes(root, "decisions")):
        text = read(p)
        status = parse_frontmatter(text).get("status")
        if status != "superseded":
            for h in extract_links(text) & stems:
                idx["decisions"][h].append(p.stem)
        if status == "proposed":
            idx["proposed"].add(p.stem)
    for p, fm in all_lessons(root):
        if fm.get("status") not in ("active", "proposed"):
            continue
        scope = link_slug(fm.get("scope"))
        if scope in stems and cur[scope].parent.name == "projects":
            idx["hub_lessons"][scope].append((p.stem, fm))
        for h in extract_links(read(p)) & stems - {scope}:
            idx["lessons"][h].append(p.stem)
    idx["manual"] = {}
    for stem, p in cur.items():
        links = extract_links(read(p), strip_auto=True)
        idx["manual"][stem] = links
        for t in sorted(links & stems - {stem}):
            idx["inbound"][t].append(stem)
    co: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for (a, b), count in pair_freq.items():
        score = count / math.sqrt(max(doc_freq[a] * doc_freq[b], 1))
        if count >= 2 and score >= 0.3:
            co[a].append((-score, b))
            co[b].append((-score, a))
    idx["co"] = {k: [x for _, x in sorted(v)] for k, v in co.items()}
    return idx


def render_block(stem: str, is_hub: bool, idx: dict) -> str:
    manual = idx["manual"][stem]
    lines: list[str] = []

    def group(label: str, items: list[str], limit: int) -> None:
        picked = [x for x in dict.fromkeys(items) if x != stem and x not in manual][:limit]
        if picked:
            lines.append(f"- **{label}** : " + " · ".join(
                f"[[{x}]]" + (" *(proposée)*" if x in idx["proposed"] else "") for x in picked))

    if is_hub and idx["hub_lessons"][stem]:
        lines.append("- **Leçons du projet** :")
        for slug, fm in idx["hub_lessons"][stem][:40]:
            until = fm.get("quarantine_until")
            flag = "" if fm.get("status") == "active" else (
                f" *(en quarantaine jusqu'au {until})*" if until else " *(proposée)*")
            lines.append(f"  - [[{slug}]] : {fm.get('rule') or fm.get('description') or ''}{flag}")
    group("Décisions", idx["decisions"][stem], 8)
    group("Leçons liées", idx["lessons"][stem], 6)
    group("Sessions récentes", idx["sessions"][stem], 5)
    group("Dailies récentes", idx["dailies"][stem], 5)
    group("Liens entrants", idx["inbound"][stem], 10)
    group("Souvent associé", [x for x in idx["co"].get(stem, []) if x not in idx["inbound"][stem]], 6)
    return "\n".join([AUTO_HEADING, AUTO_START, *lines, AUTO_END]) + "\n" if lines else ""


def refresh_blocks(root: Path, dry: bool = False) -> int:
    cur = curated(root)
    idx = _indexes(root, cur)
    updated = 0
    for stem, p in sorted(cur.items()):
        text = read(p)
        if is_stable(text):
            continue
        base = strip_auto_block(text)
        block = render_block(stem, p.parent.name == "projects", idx)
        new = f"{base}\n{block}" if block else base
        if new != text:
            updated += 1
            if not dry:
                p.write_text(new, encoding="utf-8")
    return updated


def rewire(root: Path, dry: bool = False) -> dict:
    names = all_names(root)
    fixed = fix_alias_links(root, alias_map(root, names), names, dry)
    return {"alias_fixed": fixed, "blocks_updated": refresh_blocks(root, dry), "curated": len(curated(root))}


def graph_health(root: Path) -> dict:
    cur, names = curated(root), all_names(root)
    in_degree: Counter = Counter()
    broken: Counter = Counter()
    for p in walk_md(root):
        path = rel(root, p)
        if path.startswith("_meta/") or path == "index.md":
            continue
        for t in extract_links(read(p)):
            if t in names:
                in_degree[t] += 1
            elif not path.startswith("raw/"):
                broken[t] += 1
    hub_links: set[str] = set()
    for p in top_notes(root, "projects"):
        hub_links |= extract_links(read(p))
    map_links = set(hub_links)
    for p in top_notes(root, "maps"):
        map_links |= extract_links(read(p))
    return {
        "curated": len(cur),
        "orphans": [rel(root, p) for stem, p in sorted(cur.items()) if in_degree[stem] == 0][:25],
        "unlinked_entities": [p.stem for p in top_notes(root, "entities") if p.stem not in hub_links][:25],
        "unlinked_notes": [p.stem for p in top_notes(root, "notes") if p.stem not in map_links][:25],
        "broken": broken.most_common(20),
    }


def format_health(h: dict) -> str:
    none = "(aucune)"
    return "\n".join([
        f"- Fiches tissées : {h['curated']}",
        f"- Orphelines (0 lien entrant) : {', '.join(h['orphans']) or none}",
        f"- Entités absentes des hubs projet : {', '.join(h['unlinked_entities']) or none}",
        f"- Notes absentes des hubs et cartes : {', '.join(h['unlinked_notes']) or none}",
        "- Liens vers des notes absentes (hors raw/) : "
        + (", ".join(f"[[{k}]] ({v}×)" for k, v in h["broken"]) or "(aucun)"),
    ])
