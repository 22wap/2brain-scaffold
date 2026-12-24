"""Apply dream actions behind guards, record them in a per-day manifest, undo them."""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import cards
from config import BrainError
from dream import quarantine
from dream.weave import is_stable
from notes import (append_under_section, as_list, clean_fact, extract_links, fact_line, is_slug, link_target,
                   parse_frontmatter, proof, rewrite_links, set_field, sha, slugify, split_frontmatter, yq, ylinks)
from vault import alias_map, all_names, curated, read, rel

STATE_DIR = "_meta/state/dream"
ACTIONS = ("synthese", "fait", "decision", "note", "lien", "classement")  # what the model may ask for
KINDS = {"synthese": "Synthèse", "fait": "Fait", "decision": "Décision", "note": "Note", "lien": "Lien",
         "classement": "Classement", "archive": "Historique",
         "lecon": "Leçon", "revue": "Relecture"}  # the last two only in manifests written before the cards
NOTE_DIRS = ("entities", "projects", "notes", "maps")
CARD_DIRS = ("entities", "projects", "profile")
# Per night: technique and paperwork must not drown people and projects.
QUOTAS = {"decision": 2, "note": 1, "lien": 3, "tech": 3}
TECH_KINDS = ("machine", "service", "tool", "agent")
KEEP_OBSERVATIONS = 15  # in a hub; the older ones move, verbatim, to its history file
NOTE_KINDS = {"concept", "howto", "reference"}
MAX_NAME = 100


def one_line(value) -> str:
    return " ".join(str(value or "").split())


def _seen(fact: str, text: str) -> bool:
    norm = lambda s: re.sub(r"\W+", " ", s.lower()).strip()
    probe = norm(fact)[:80]
    return bool(probe) and probe in norm(text)


# --------------------------------------------------------------- manifest ---

def manifest_path(root: Path, day: dt.date) -> Path:
    return root / STATE_DIR / f"{day}.json"


def load_manifest(root: Path, day: dt.date) -> dict:
    path = manifest_path(root, day)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"day": str(day), "host": "", "commit_before": "", "finished": "", "actions": [], "promoted": [],
            "weave": {}, "check_new": [], "rollups": []}


def save_manifest(root: Path, day: dt.date, data: dict) -> None:
    path = manifest_path(root, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def next_id(manifest: dict) -> int:
    return max((a.get("id", 0) for a in manifest.get("actions") or []), default=0) + 1


# ------------------------------------------------------------------ apply ---

class Applier:
    """Writes only notes of the allowlist (never raw/ except archived captures, _meta/, journal/, START.md,
    index.md or a stable note) and needs evidence ids from the day's material. Only the summary sections of a
    card are rewritten, the rest is appended. Decisions wait in quarantine; preferences.md, which tells every
    agent how to behave, only gets proposals."""

    def __init__(self, root: Path, day: dt.date, today: dt.date, valid_ids: set[str],
                 quarantine_days: int = 7, source: str = "daily"):
        self.root, self.day, self.today = root, day, today
        self.valid = set(valid_ids)
        self.quarantine_days, self.source = quarantine_days, source
        self.names = all_names(root)
        self.aliases = alias_map(root, self.names)
        self.curated = set(curated(root))

    def apply(self, actions, limit: int, start_id: int = 1,
              on_record: Callable[[dict], None] | None = None) -> list[dict]:
        """Apply up to `limit` actions; `on_record` persists each record as soon as it is applied."""
        applied: list[dict] = []
        used: Counter = Counter()
        for action in actions if isinstance(actions, list) else []:
            if len(applied) >= limit:
                break
            if not isinstance(action, dict):
                continue
            quota = self.quota(action)
            if used[quota] >= QUOTAS.get(quota, limit):
                continue
            record = self.one(action)
            if record:
                used[quota] += 1
                record.update(id=start_id + len(applied), undone=False, source=self.source)
                applied.append(record)
                if on_record:
                    on_record(record)
        return applied

    def one(self, action: dict) -> dict | None:
        kind = slugify(action.get("type", ""))
        title = one_line(action.get("titre"))
        evidence = [e for e in dict.fromkeys(as_list(action.get("preuves"))) if e in self.valid]
        if kind not in ACTIONS or not title or not evidence:
            return None
        ops: list[dict] = []
        try:
            target = getattr(self, f"_{kind}")(action, title, evidence, ops)
        except (OSError, ValueError):  # odd paths or content from the model: skip this action only
            target = None
        if not target:
            for op in reversed(ops):
                _revert(self.root, op)
            return None
        confidence = str(action.get("confiance") or "medium")
        return {"type": kind, "titre": title, "cible": target, "preuves": evidence,
                "apercu": one_line(action.get("contenu"))[:400],
                "confiance": confidence if confidence in ("low", "medium", "high") else "medium", "ops": ops}

    def quota(self, action: dict) -> str:
        kind = slugify(action.get("type", ""))
        if kind != "fait":
            return kind
        path = self.card(action.get("cible"))
        what = parse_frontmatter(read(path)).get("kind") if path else action.get("kind")
        return "tech" if what in TECH_KINDS or action.get("section") == "reperes" else kind

    # ---- helpers
    def card(self, cible) -> Path | None:
        """The existing card aimed at, even when the model picked the wrong folder or an alias."""
        path = self.target(cible, CARD_DIRS)
        if path is not None:
            return path
        slug = self.canon(Path(str(cible or "")).stem)
        return next((p for f in CARD_DIRS if slug and (p := self.root / f / f"{slug}.md").is_file()), None)

    def known_links(self, text: str) -> str:
        """A link to a note that does not exist becomes plain text again."""
        def repl(m: re.Match) -> str:
            target = link_target(m.group(1))
            return m.group(0) if target in self.names or self.canon(target) in self.names \
                else (m.group(3) or "").lstrip("\\|") or target
        return rewrite_links(text, repl)

    def canon(self, slug: str) -> str:
        s = slugify(slug)
        return self.aliases.get(s, s)

    def unique(self, slug: str) -> str:
        """`slug`, else `slug-2`, `slug-3`… (Obsidian resolves a link by file name)."""
        candidate, n = slug, 2
        while candidate in self.names:
            candidate, n = f"{slug}-{n}", n + 1
        return candidate

    def hub(self, slug: str) -> Path | None:
        path = self.root / "projects" / f"{slug}.md"
        return path if slug and path.is_file() else None

    def target(self, cible, folders: tuple[str, ...], allow_missing: bool = False) -> Path | None:
        """A top-level note of an allowed folder, named by a slug (checked before touching the disk);
        an alias of an existing note resolves to that note."""
        parts = str(cible or "").strip().removeprefix("./").split("/")
        if len(parts) != 2 or parts[0] not in folders:
            return None
        stem = parts[1].removesuffix(".md")
        if not is_slug(stem) or len(stem) > MAX_NAME:
            return None
        path = self.root / parts[0] / f"{stem}.md"
        if not path.is_file() and stem in self.aliases:
            canon = self.aliases[stem]
            path = next((self.root / f / f"{canon}.md" for f in folders if (self.root / f / f"{canon}.md").is_file()),
                        path)
        if not path.resolve().is_relative_to(self.root.resolve()):
            return None
        return path if path.is_file() or allow_missing else None

    def _create(self, path: Path, text: str, ops: list) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as fh:
            fh.write(text)
        self.names.add(path.stem)
        if path.parent.name in NOTE_DIRS:
            self.curated.add(path.stem)
        ops.append({"op": "create", "path": rel(self.root, path), "after_sha": sha(text)})
        return rel(self.root, path)

    def _write(self, path: Path, text: str, new: str, line: str, ops: list) -> None:
        path.write_text(new, encoding="utf-8")
        ops.append({"op": "modify", "path": rel(self.root, path), "before": text, "after_sha": sha(new), "line": line})

    def _append(self, path: Path, headings: tuple[str, ...], line: str, ops: list, text: str) -> None:
        new = set_field(append_under_section(text, headings, line), "updated", self.today.isoformat())
        self._write(path, text, new, line, ops)

    def _header(self, kind: str, description: str, *fields: str) -> list[str]:
        return ["---", f"type: {kind}", f"description: {yq(description)}", f"created: {self.day}",
                f"updated: {self.today}", *fields, "auto_applied: true", "---"]

    def tidy_hub(self, path: Path) -> dict | None:
        """Move the oldest observations of a long hub, verbatim, to projects/<slug>/<slug>-historique.md."""
        text, headings = read(path), cards.SECTIONS["observations"]
        items = [i.rstrip() for i in re.split(r"^(?=- )", cards.section_body(text, headings), flags=re.M) if i.strip()]
        dated = sorted((m.group(1), n) for n, i in enumerate(items)
                       if (m := re.match(r"- (?:~~)?(\d{4}-\d{2}-\d{2})", i)))
        if len(dated) <= KEEP_OBSERVATIONS or is_stable(text):
            return None
        old = {n for _, n in dated[:-KEEP_OBSERVATIONS]}
        moved = "\n".join(items[n] for n in sorted(old))
        kept = "\n".join(i for n, i in enumerate(items) if n not in old)
        history, ops = cards.history_path(self.root, path), []
        if history.is_file():
            before = read(history)
            self._write(history, before, append_under_section(before, headings, moved), "", ops)
        else:
            self._create(history, "\n".join([
                "---", "type: history", f"description: {yq(f'Historique de {path.stem} : ce qui est sorti du hub.')}",
                f"created: {self.today}", f"updated: {self.today}", "status: active",
                f"project: {yq(f'[[{path.stem}]]')}", "---", f"# Historique — {path.stem}", "",
                headings[0], moved, "",
            ]), ops)
        if f"[[{history.stem}]]" not in text:
            kept += f"\n- Plus ancien : [[{history.stem}]]."
        self._write(path, text, set_field(cards.replace_section(text, headings, kept), "updated",
                                          self.today.isoformat()), "", ops)
        return {"type": "archive", "titre": f"{len(old)} observations rangées dans l'historique",
                "cible": rel(self.root, path), "preuves": [], "confiance": "high", "undone": False,
                "source": self.source, "ops": ops}

    # ---- action types
    def _synthese(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        """Rewrite one summary section of an existing card; the old text stays in the manifest."""
        section = str(a.get("section") or "").strip()
        path = self.card(a.get("cible"))
        if path is None or section not in cards.REWRITABLE or path.stem == "preferences":
            return None
        text = read(path)
        body = re.sub(r"\A#+ .*\n+", "", self.known_links(str(a.get("contenu") or "").strip())).strip()
        old = cards.section_body(text, cards.SECTIONS[section])
        if (not body or body == old or re.search(r"^#{1,2} ", body, re.M) or is_stable(text)
                or len(body.split()) > cards.REWRITABLE[section] * 1.3):
            return None
        new = set_field(cards.replace_section(text, cards.SECTIONS[section], body), "updated", self.today.isoformat())
        self._write(path, text, new, "", ops)
        ops[-1].update(section=section, old=old, new=body)
        return rel(self.root, path)

    def _decision(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        content = str(a.get("contenu") or "").strip()
        base = slugify(re.sub(r"^\d{4}-\d{2}-\d{2}-", "", Path(str(a.get("cible") or "")).stem)) or slugify(title)
        if not content or not base:
            return None
        project = self.canon(str(a.get("projet") or ""))
        until = quarantine.until(self.today, self.quarantine_days)
        text = "\n".join([
            *self._header(
                "decision", title, "status: proposed", f"quarantine_until: {until}",
                f"project: {yq(f'[[{project}]]') if self.hub(project) else chr(34) * 2}",
                f"evidence: {ylinks(evidence)}", "supersedes: []", 'superseded_by: ""', 'review_on: ""',
            ),
            f"# {title}", "", "## Contexte",
            f"Consignée par le rêve du {self.day} : proposée, acceptée sauf annulation après le "
            f"{until}.", "",
            "## Décision", content, "", "## Preuves", *[f"- [[{e}]]" for e in evidence], "",
            "## Conséquences", "(à préciser si besoin)", "",
        ])
        return self._create(self.root / "decisions" / f"{self.unique(f'{self.day}-{base}')}.md", text, ops)

    def _fait(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        fact = clean_fact(self.known_links(str(a.get("contenu") or "")))
        if not fact:
            return None
        path = self.card(a.get("cible")) or self.target(a.get("cible"), NOTE_DIRS)
        if path is None and a.get("nom"):  # the person already has a card under another file name
            path = self.card(f"entities/{slugify(a['nom'])}.md")
        if path is not None and path.stem == "preferences":
            return self._propose(rel(self.root, path), fact, evidence, ops)
        line = fact_line(self.day, fact, evidence)
        if path is not None:
            text = read(path)
            if is_stable(text) or _seen(fact, text):
                return None
            section = cards.section_for(text, str(a.get("section") or ""))
            self._append(path, cards.SECTIONS[section], line, ops, text)
            return rel(self.root, path)
        path = self.target(a.get("cible"), ("entities",), allow_missing=True)
        kind = str(a.get("kind") or "").lower()
        if path is None or path.stem in self.names or kind not in cards.ENTITY_KINDS:
            return None
        aliases = [one_line(x) for x in as_list(a.get("aliases"))]
        aliases = [x for x in aliases if slugify(x) not in self.aliases and slugify(x) not in self.names]
        text = cards.render_new(one_line(a.get("nom")) or title, kind, one_line(a.get("description")) or title,
                                aliases, self.day, self.today, auto=True)
        section = cards.section_for(text, str(a.get("section") or ""))
        target = self._create(path, append_under_section(text, cards.SECTIONS[section], line), ops)
        self.aliases = alias_map(self.root, self.names)  # the next action may already name this person
        return target

    def _propose(self, target: str, fact: str, evidence: list[str], ops: list) -> str | None:
        """A preference is an instruction every agent loads: it waits for the owner as a proposal."""
        path = self.root / "inbox" / "proposals" / f"{self.day}-reve.md"
        line = f"- [ ] {target} : {fact}{proof(evidence)}"
        if not path.is_file():
            return self._create(path, "\n".join([
                "---", "type: proposal", f"description: {yq(f'Propositions du rêve du {self.day} sur les préférences.')}",
                f"created: {self.day}", f"updated: {self.today}", "status: open", "auto_applied: true", "---",
                f"# Propositions du rêve du {self.day}", "",
                "Reporte dans la note visée ce que tu acceptes et coche la ligne ; "
                "passe `status: reviewed` quand tout est traité.", "", line, "",
            ]), ops)
        text = read(path)
        if _seen(fact, text):
            return None
        self._write(path, text, set_field(text.rstrip("\n") + f"\n{line}\n", "updated", self.today.isoformat()),
                    line, ops)
        return rel(self.root, path)

    def _note(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        content = str(a.get("contenu") or "").strip()
        slug = self.canon(Path(str(a.get("cible") or "")).stem or title)
        if not content or not slug:
            return None
        path = self.root / "notes" / f"{slug}.md"
        if path.is_file():
            text = read(path)
            if is_stable(text) or _seen(content, text):
                return None
            self._append(path, ("## Observations", "## Mises à jour"), fact_line(self.day, content[:400], evidence),
                         ops, text)
            return rel(self.root, path)
        if slug in self.names:
            return None
        kind = str(a.get("kind") or "").lower()
        related = sorted(s for s in extract_links(content) if s in self.curated)[:8]
        text = "\n".join([
            *self._header("note", title, f"kind: {kind if kind in NOTE_KINDS else 'concept'}", "status: draft",
                          f"sources: {ylinks(evidence)}", f"related: {ylinks(related)}"),
            f"# {title}", "", content, "",
        ])
        return self._create(path, text, ops)

    def _lien(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        path = self.target(a.get("cible"), NOTE_DIRS)
        linked = self.canon(str(a.get("lie") or "").strip().strip("[]"))
        if path is None or linked not in self.curated or linked == path.stem:
            return None
        text = read(path)
        if is_stable(text) or linked in extract_links(text, strip_auto=True):
            return None
        reason = one_line(a.get("contenu"))
        headings = {"entities": ("## Relations", "## Liens"), "projects": ("## Entités", "## Liens")}
        line = f"- [[{linked}]]" + (f" — {reason}" if reason else "")
        self._append(path, headings.get(path.parent.name, ("## Liens", "## Voir aussi")), line, ops, text)
        return rel(self.root, path)

    def _classement(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        """File a capture into a note and archive it in raw/inbox/, so the evidence link stays valid."""
        capture = str(a.get("capture") or "").strip() or next(
            (f"inbox/{e}.md" for e in evidence if (self.root / "inbox" / f"{e}.md").is_file()), "")
        if not re.fullmatch(r"inbox/[^/]+\.md", capture) or Path(capture).stem not in self.valid:
            return None
        source, archive = self.root / capture, self.root / "raw" / capture
        path = self.target(a.get("cible"), NOTE_DIRS)
        if not source.is_file() or archive.exists() or path is None:
            return None
        text = read(path)
        if is_stable(text):
            return None
        body = [x for x in split_frontmatter(read(source))[1].splitlines() if x.strip() and not x.startswith("#")]
        summary = one_line(a.get("contenu")) or (body[0] if body else title)
        self._append(path, ("## Observations",), fact_line(self.day, f"(capture rangée) {summary[:400]}", evidence),
                     ops, text)
        archive.parent.mkdir(parents=True, exist_ok=True)
        source.rename(archive)
        ops.append({"op": "move", "path": capture, "dest": rel(self.root, archive)})
        return rel(self.root, path)


# ------------------------------------------------------------------- undo ---

def undo(root: Path, manifest: dict, targets: list[str], dry: bool = False) -> tuple[list[int], list[str]]:
    """Revert actions, newest first.
    Returns the ids undone and the files kept because they changed since the dream."""
    bad = [t for t in targets if not t.isdigit() and t.lower() != "all"]
    if bad:
        raise BrainError(f"cible d'annulation invalide : {', '.join(bad)} (numéro ou all)")
    every = any(t.lower() == "all" for t in targets)
    wanted = {int(t) for t in targets if t.isdigit()}
    done, kept = [], []
    for record in reversed(manifest.get("actions") or []):
        if record.get("undone") or not (every or record.get("id") in wanted):
            continue
        if not dry:
            kept += [note for op in reversed(record.get("ops") or []) if (note := _revert(root, op))]
            record["undone"] = True
        done.append(record["id"])
    return sorted(done), kept


def _revert(root: Path, op: dict) -> str | None:
    """Undo one file operation; returns a message when a file edited since is kept as it is."""
    path = root / op["path"]
    if not path.resolve().is_relative_to(root.resolve()):
        return None
    if op["op"] == "create" and path.is_file():
        if sha(read(path)) != op.get("after_sha"):
            return f"{op['path']} gardé : modifié depuis sa création"
        path.unlink()
    elif op["op"] == "modify" and path.is_file():
        current = read(path)
        lines = current.split("\n")
        if sha(current) == op["after_sha"]:
            path.write_text(op["before"], encoding="utf-8")
        elif op.get("section") and cards.section_body(current, cards.SECTIONS[op["section"]]) == op["new"]:
            path.write_text(cards.replace_section(current, cards.SECTIONS[op["section"]], op["old"]), encoding="utf-8")
        elif op.get("line") and op["line"] in lines:  # edited since: remove only our line
            del lines[len(lines) - 1 - lines[::-1].index(op["line"])]
            path.write_text("\n".join(lines), encoding="utf-8")
        else:
            return f"{op['path']} gardé : modifié depuis"
    elif op["op"] == "move":
        dest = root / op["dest"]
        if dest.is_file() and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            dest.rename(path)
    return None


def mark_undone_in_daily(root: Path, day: dt.date, ids: list[int]) -> None:
    path = root / "journal" / f"{day.year}" / f"{day}.md"
    if not path.is_file() or not ids:
        return
    text = read(path)
    head, sep, rest = text.partition("## Actions appliquées")
    if not sep:
        return
    section, nxt, tail = rest.partition("\n## ")
    for n in ids:
        section = re.sub(rf"^({n}\. (?!.*\*\(annulé\)\*$).*)$", r"\1 *(annulé)*", section, flags=re.M)
    path.write_text(head + sep + section + nxt + tail, encoding="utf-8")
