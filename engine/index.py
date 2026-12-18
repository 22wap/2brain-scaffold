"""Generate index.md: the small boot map (projects, cwd table, entities, knowledge, decisions)."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict
from pathlib import Path

from dream.lessons import state as lesson_state
from notes import as_list, parse_frontmatter
from project import load_rules
from vault import read_head, rel, walk_md

DAILY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _line(path: Path, fm: dict, extra: str = "") -> str:
    return f"- [[{path.stem}]] : {fm.get('description') or ''}{extra}"


def _grouped(items: list[tuple[Path, dict]], default: str) -> list[str]:
    kinds = sorted({fm.get("kind") or default for _, fm in items})
    return [
        f"- **{k}** : " + " · ".join(f"[[{p.stem}]]" for p, fm in items if (fm.get("kind") or default) == k)
        for k in kinds
    ]


def _cwd_table(root: Path) -> list[str]:
    rules = load_rules(root)
    if not rules:
        return ["- (aucun hub n'a de `cwd:` ou de `remote:`)"]
    out = ["| Dossier (cwd) | Dépôt (remote) | Projet |", "|---|---|---|"]
    for r in rules:
        cwd = " · ".join(f"`{c}`" for c in r.cwd)
        remote = " · ".join(f"`{x}`" for x in r.remote)
        out.append(f"| {cwd} | {remote} | [[{r.slug}]] |")
    return out


def render(root: Path, today: dt.date, created: str) -> str:
    by_type: dict[str, list[tuple[Path, dict]]] = defaultdict(list)
    sessions, dailies = [], []
    for p in walk_md(root):
        parts = rel(root, p).split("/")
        if parts[0] == "_meta" or parts in (["index.md"], ["START.md"]):
            continue
        if parts[0] == "raw":
            if parts[1:2] == ["sessions"]:
                sessions.append(p.stem)
            continue
        if parts[0] == "journal":
            if DAILY_RE.match(p.stem):
                dailies.append(p.stem)
            continue
        fm = parse_frontmatter(read_head(p))
        if fm:
            by_type[str(fm.get("type") or "?")].append((p, fm))
    get = lambda *types: sorted((x for t in types for x in by_type.get(t, [])), key=lambda x: x[0].stem)

    out = [
        "---", "type: map",
        'description: "Carte générée du cerveau : projets, dossiers → projet, entités, savoir, décisions en vigueur."',
        f"created: {created}", f"updated: {today.isoformat()}", "status: active", "---",
        "# Index du cerveau", "",
        "> Généré par `brain index` : **ne pas éditer**. Contrat : [[START]]. "
        "Profil toujours chargé : [[owner]], [[preferences]].", "",
        "## Projets et domaines",
    ]
    for p, fm in get("project", "area"):
        if p.parent.name != "projects":
            continue
        tag = " · domaine" if fm.get("type") == "area" else ""
        tag += f" · {fm['status']}" if fm.get("status") not in (None, "", "active") else ""
        aliases = as_list(fm.get("aliases"))
        tag += f" · alias : {', '.join(aliases)}" if aliases else ""
        out.append(_line(p, fm, tag))
    out += ["", "## Dossier → projet", *_cwd_table(root), "",
            "> `brain project [chemin]` applique cette table : glob le plus précis, sinon remote git."]

    entities = [x for x in get("entity") if x[0].parent.name == "entities"]
    if entities:
        out += ["", "## Entités (ouvrir la note pour le détail)", *_grouped(entities, "autre")]
    maps = [x for x in get("map") if x[0].parent.name == "maps"]
    if maps:
        out += ["", "## Cartes", *[_line(p, fm) for p, fm in maps]]
    notes_ = [x for x in get("note") if x[0].parent.name == "notes"]
    if notes_:
        out += ["", "## Notes (le nom = la thèse)", *_grouped(notes_, "concept")]
    sources = [x for x in get("source") if x[0].parent.name in ("sources", x[0].stem)]
    if sources:
        out += ["", "## Sources", *[_line(p, fm) for p, fm in sources]]

    decisions = sorted(by_type.get("decision", []), key=lambda x: x[0].stem, reverse=True)
    transverse = [x for x in decisions if x[1].get("status") == "accepted" and not x[1].get("project")]
    out += ["", "## Décisions transverses en vigueur",
            "> Celles d'un projet sont listées dans son hub `projects/<slug>.md`.",
            *([_line(p, fm) for p, fm in transverse] or ["- (aucune)"])]
    proposed = [p for p, fm in decisions if fm.get("status") == "proposed"]
    if proposed:
        out += ["", "## Décisions proposées (à valider, ou en quarantaine si écrites par le rêve)",
                " · ".join(f"[[{p.stem}]]" for p in proposed)]

    today_states = Counter(lesson_state(fm, today) for _, fm in by_type.get("lesson", []))
    out += [
        "", "## Leçons",
        f"- {today_states['active'] + today_states['review']} actives (dont {today_states['review']} à revoir), "
        f"{today_states['quarantine']} en quarantaine, {today_states['proposed']} proposées. "
        "Elles ne sont pas listées ici : celles d'un projet sont dans le bloc « Réseau (auto) » de son hub.",
        "- Chercher avant une action risquée : `rg -il '<mot>' lessons/`, puis ne garder que `status: active`.",
    ]
    proposals = [x for x in get("proposal") if x[1].get("status") == "open"]
    if proposals:
        out += ["", "## Propositions ouvertes (inbox)", *[_line(p, fm) for p, fm in proposals]]

    sessions.sort(reverse=True)
    out += ["", "## Récent",
            f"- Sessions : {len(sessions)} dans `raw/sessions/`"
            + (" ; dernières : " + ", ".join(f"[[{s}]]" for s in sessions[:5]) if sessions else ""),
            f"- Journal : {len(dailies)} dailies" + (f" ; dernière : [[{max(dailies)}]]" if dailies else ""), ""]
    return "\n".join(out)


def build(root: Path, today: dt.date | None = None, write: bool = True) -> bool:
    """Regenerate index.md; returns True when its content (besides `updated:`) changed."""
    today = today or dt.date.today()
    path = root / "index.md"
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    created = re.search(r"^created:\s*(\S+)", old, re.M)
    new = render(root, today, created.group(1) if created else today.isoformat())
    same = lambda s: [line for line in s.splitlines() if not line.startswith("updated:")]
    if same(old) == same(new):
        return False
    if write:
        path.write_text(new, encoding="utf-8")
    return True
