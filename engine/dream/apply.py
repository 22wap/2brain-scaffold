"""Apply dream actions behind guards, record them in a per-day manifest, undo them."""
from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable
from pathlib import Path

from config import BrainError
from dream import lessons
from dream.weave import is_stable
from notes import (append_under_section, as_list, clean_fact, extract_links, fact_line, is_slug, proof, set_field,
                   sha, slugify, split_frontmatter, yq, ylinks)
from vault import alias_map, all_names, curated, read, rel

STATE_DIR = "_meta/state/dream"
ACTIONS = ("lecon", "decision", "fait", "note", "lien", "classement")  # what the model may ask for
KINDS = {"lecon": "Leçon", "decision": "Décision", "fait": "Fait", "note": "Note", "lien": "Lien",
         "classement": "Classement", "revue": "Relecture"}
NOTE_DIRS = ("entities", "projects", "notes", "maps")  # facts and links land here; profile/ never
ENTITY_KINDS = {"person", "company", "service", "tool", "machine", "agent", "place"}
NOTE_KINDS = {"concept", "howto", "reference"}
RETIRED = ("retired", "superseded")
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
    """Writes only notes of the allowlist (never raw/ except archived captures, _meta/, journal/, profile/,
    START.md, index.md or a stable note), never overwrites, and needs evidence ids from the day's material.
    Lessons and decisions it writes wait in quarantine (`proposed`) before they count."""

    def __init__(self, root: Path, day: dt.date, today: dt.date, valid_ids: set[str],
                 quarantine_days: int = 7, review_days: int = 60):
        self.root, self.day, self.today = root, day, today
        self.valid = set(valid_ids)
        self.quarantine_days, self.review_days = quarantine_days, review_days
        self.names = all_names(root)
        self.aliases = alias_map(root, self.names)
        self.curated = set(curated(root))

    def apply(self, actions, limit: int, start_id: int = 1,
              on_record: Callable[[dict], None] | None = None) -> list[dict]:
        """Apply up to `limit` actions; `on_record` persists each record as soon as it is applied."""
        applied: list[dict] = []
        for action in actions if isinstance(actions, list) else []:
            if len(applied) >= limit:
                break
            record = self.one(action) if isinstance(action, dict) else None
            if record:
                record.update(id=start_id + len(applied), undone=False, source="daily")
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
                "confiance": confidence if confidence in ("low", "medium", "high") else "medium", "ops": ops}

    # ---- helpers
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

    def _quarantine(self) -> dict[str, str]:
        return lessons.quarantine_fields(self.today, self.quarantine_days, self.review_days)

    # ---- action types
    def _lecon(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        applies_when, rule = one_line(a.get("applies_when")), one_line(a.get("rule"))
        base = slugify(Path(str(a.get("cible") or "")).stem) or slugify(title)
        if not (applies_when and rule and base):
            return None
        status = self._quarantine()
        duplicate = lessons.find_duplicate(self.root, rule)
        if duplicate:
            path, fm = duplicate
            return self._revive(path, status, evidence, ops) if fm.get("status") in RETIRED else None
        project = self.canon(str(a.get("projet") or ""))
        confidence = str(a.get("confiance") or "medium")
        text = "\n".join([
            *self._header(
                "lesson", rule, f"status: {status['status']}",
                f"scope: {yq(f'[[{project}]]') if self.hub(project) else 'global'}",
                f"applies_when: {yq(applies_when)}", f"rule: {yq(rule)}", f"evidence: {ylinks(evidence)}",
                f"confidence: {confidence if confidence in ('low', 'medium', 'high') else 'medium'}",
                f"last_validated: {self.today}", f"review_by: {status['review_by']}",
                f"quarantine_until: {status['quarantine_until']}", "embedded_in: []", "supersedes: []",
            ),
            f"# {title}", "", "## Contexte", str(a.get("contenu") or applies_when).strip(), "",
            "## Règle", rule, "", "## Preuves", *[f"- [[{e}]]" for e in evidence], "",
            "## Limites / contre-exemples", "(à compléter si un cas échappe)", "",
        ])
        return self._create(self.root / "lessons" / f"{self.unique(base)}.md", text, ops)

    def _revive(self, path: Path, status: dict[str, str], evidence: list[str], ops: list) -> str:
        """A retired or superseded lesson learned again goes back to quarantine with its new evidence."""
        text = read(path)
        line = fact_line(self.day, "réactivée par le rêve", evidence)
        new = append_under_section(text, ("## Preuves",), line)
        for key, value in (("status", status["status"]), ("quarantine_until", status["quarantine_until"]),
                           ("review_by", status["review_by"]), ("last_validated", self.today.isoformat()),
                           ("updated", self.today.isoformat())):
            new = set_field(new, key, value)
        self._write(path, text, new, line, ops)
        return rel(self.root, path)

    def _decision(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        content = str(a.get("contenu") or "").strip()
        base = slugify(re.sub(r"^\d{4}-\d{2}-\d{2}-", "", Path(str(a.get("cible") or "")).stem)) or slugify(title)
        if not content or not base:
            return None
        project = self.canon(str(a.get("projet") or ""))
        status = self._quarantine()
        text = "\n".join([
            *self._header(
                "decision", title, f"status: {status['status']}", f"quarantine_until: {status['quarantine_until']}",
                f"project: {yq(f'[[{project}]]') if self.hub(project) else chr(34) * 2}",
                f"evidence: {ylinks(evidence)}", "supersedes: []", 'superseded_by: ""', 'review_on: ""',
            ),
            f"# {title}", "", "## Contexte",
            f"Consignée par le rêve du {self.day} : proposée, acceptée sauf annulation après le "
            f"{status['quarantine_until']}.", "",
            "## Décision", content, "", "## Preuves", *[f"- [[{e}]]" for e in evidence], "",
            "## Conséquences", "(à préciser si besoin)", "",
        ])
        return self._create(self.root / "decisions" / f"{self.unique(f'{self.day}-{base}')}.md", text, ops)

    def _fait(self, a: dict, title: str, evidence: list[str], ops: list) -> str | None:
        fact = clean_fact(a.get("contenu") or "")
        if not fact:
            return None
        profile = self.target(a.get("cible"), ("profile",), allow_missing=True)
        if profile is not None:
            return self._propose(rel(self.root, profile), fact, evidence, ops)
        path = self.target(a.get("cible"), NOTE_DIRS, allow_missing=True)
        if path is None:
            return None
        line = fact_line(self.day, fact, evidence)
        if path.is_file():
            text = read(path)
            if is_stable(text) or _seen(fact, text):
                return None
            self._append(path, ("## Observations",), line, ops, text)
            return rel(self.root, path)
        if path.parent.name != "entities" or path.stem in self.names:
            return None
        kind = str(a.get("kind") or "").lower()
        text = "\n".join([
            *self._header("entity", title, f"kind: {kind if kind in ENTITY_KINDS else 'service'}",
                          "status: active", "aliases: []", 'url: ""'),
            f"# {title}", "", "## En bref", fact, "", "## Relations", "", "## Observations", line, "",
        ])
        return self._create(path, text, ops)

    def _propose(self, target: str, fact: str, evidence: list[str], ops: list) -> str | None:
        """Facts about the owner never land in profile/ (loaded by every agent): they become a proposal."""
        path = self.root / "inbox" / "proposals" / f"{self.day}-reve.md"
        line = f"- [ ] {target} : {fact}{proof(evidence)}"
        if not path.is_file():
            return self._create(path, "\n".join([
                "---", "type: proposal", f"description: {yq(f'Propositions du rêve du {self.day} sur le profil.')}",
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
    """Revert actions, newest first. `all` leaves the lesson review cycle alone (undo those by number).
    Returns the ids undone and the files kept because they changed since the dream."""
    bad = [t for t in targets if not t.isdigit() and t.lower() != "all"]
    if bad:
        raise BrainError(f"cible d'annulation invalide : {', '.join(bad)} (numéro ou all)")
    every = any(t.lower() == "all" for t in targets)
    wanted = {int(t) for t in targets if t.isdigit()}
    done, kept = [], []
    for record in reversed(manifest.get("actions") or []):
        chosen = record.get("id") in wanted or (every and record.get("source") != "cycle")
        if record.get("undone") or not chosen:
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
