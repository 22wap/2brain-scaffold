"""One card per person, project or thing: sections, names, recall (`brain show`) and writing (`brain add`).

The top of a card is a summary that gets rewritten; stories and dated facts below are only appended."""
from __future__ import annotations

import datetime as dt
import difflib
import re
import unicodedata
from pathlib import Path

from config import BrainError
from notes import (AUTO_BLOCK_RE, append_under_section, as_list, clean_fact, parse_frontmatter, set_field, slugify,
                   strip_auto_block, yq)
from vault import alias_map, all_names, curated, read, read_head, rel, top_notes, walk_md

SECTIONS = {
    "en_bref": ("## En bref",),
    "ou_on_en_est": ("## Où on en est",),
    "en_ce_moment": ("## En ce moment",),
    "a_savoir": ("## À savoir",),
    "histoires": ("## Histoires",),
    "reperes": ("## Repères",),
    "observations": ("## Observations",),
}
REWRITABLE = {"en_bref": 130, "ou_on_en_est": 260, "en_ce_moment": 260}  # section → words
PERSON_SECTIONS = ("en_ce_moment", "a_savoir", "histoires", "observations")
OTHER_SECTIONS = ("observations", "reperes")
ENTITY_KINDS = ("person", "company", "service", "tool", "machine", "agent", "place")
# `brain add <name> <word> …`
WORDS = {"histoire": "histoires", "moment": "en_ce_moment", "savoir": "a_savoir", "fait": "observations",
         "repere": "reperes"}
MEETING_RE = re.compile(r"^(?:projects/[^/]+/|raw/docs/)(?:.*/)?[^/]*"
                        r"(?:transcri|reunion|meeting|call|compte-rendu)[^/]*\.md$", re.I)
MAX_HUB_WORDS = 1400
MAX_HITS = 15


# -------------------------------------------------------------- sections ---

def section_span(text: str, headings: tuple[str, ...]) -> tuple[int, int] | None:
    """(start, end) of the body of the first section found, outside the auto block."""
    auto = AUTO_BLOCK_RE.search(text)
    limit = auto.start() if auto else len(text)
    for heading in headings:
        m = re.compile(rf"^{re.escape(heading)}[ \t]*(?:\n|\Z)", re.M).search(text, 0, limit)
        if m:
            nxt = re.compile(r"^## ", re.M).search(text, m.end(), limit)
            return m.end(), nxt.start() if nxt else limit
    return None


def section_body(text: str, headings: tuple[str, ...]) -> str:
    span = section_span(text, headings)
    return text[span[0]:span[1]].strip() if span else ""


def replace_section(text: str, headings: tuple[str, ...], body: str) -> str:
    """Rewrite a section; a missing one is created after « En bref » (or after the title)."""
    span = section_span(text, headings)
    if span:
        tail = text[span[1]:].lstrip("\n")
        body = body.strip()
        return text[:span[0]] + (f"{body}\n" if body else "") + (f"\n{tail}" if tail else "")
    anchor = section_span(text, SECTIONS["en_bref"]) if headings != SECTIONS["en_bref"] else None
    title = re.search(r"^# .*\n", text, re.M)
    pos = anchor[1] if anchor else title.end() if title else len(text)
    tail = text[pos:].lstrip("\n")
    return text[:pos].rstrip("\n") + f"\n\n{headings[0]}\n{body.strip()}\n" + (f"\n{tail}" if tail else "")


# ----------------------------------------------------------------- names ---

def fold(text: str) -> str:
    """Lowercase without accents."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in text).lower()


def is_person(text: str) -> bool:
    fm = parse_frontmatter(text)
    return fm.get("type") == "entity" and fm.get("kind") == "person"


def names(path: Path, text: str) -> list[str]:
    """Everything a card is called: title (people), aliases, slug."""
    found = {*as_list(parse_frontmatter(text).get("aliases")), path.stem, path.stem.replace("-", " ")}
    title = re.search(r"^# (.+)$", text, re.M)
    if title and is_person(text):
        found.add(title.group(1).strip())
    return sorted((n for n in found if len(n.strip()) >= 2), key=len, reverse=True)


def name_regex(card_names: list[str]) -> re.Pattern:
    """Whole names only; to run on a text passed through `fold`."""
    return re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(fold(n)) for n in card_names) + r")(?![\w-])")


def cards(root: Path) -> dict[Path, list[str]]:
    paths = [p for folder in ("profile", "entities", "projects") for p in top_notes(root, folder)]
    return {p: names(p, read_head(p)) for p in paths}


def resolve(root: Path, name: str) -> Path:
    """The card called `name` (slug, alias, first name, typo), or an error listing the candidates."""
    query, everyone = fold(name).strip(), cards(root)
    found = [p for p, ns in everyone.items() if query in map(fold, ns)]
    if len(found) > 1:
        found = [p for p in found if p.stem == query] or found
    if not found:
        found = [p for p, ns in everyone.items() if any(query in re.split(r"[\s-]+", fold(n)) for n in ns)]
    if not found:
        flat = {fold(n): p for p, ns in everyone.items() for n in ns}
        found = list(dict.fromkeys(flat[m] for m in difflib.get_close_matches(query, flat, n=3, cutoff=0.75)))
    if len(found) == 1:
        return found[0]
    if found:
        raise BrainError(f"« {name} » : plusieurs fiches possibles : {', '.join(sorted(p.stem for p in found))}")
    raise BrainError(f"« {name} » : aucune fiche (brain new \"{name}\" \"<qui c'est>\" pour la créer)")


# ---------------------------------------------------------------- recall ---

def history_path(root: Path, card: Path) -> Path:
    return root / "projects" / card.stem / f"{card.stem}-historique.md"


def is_meeting(path: str) -> bool:
    return bool(MEETING_RE.match(path))


def mentions(root: Path, card: Path, words: list[str]) -> list[tuple[str, str]]:
    """(source, passage) wherever the card is named, newest first; with `words`, only passages about them."""
    rx, wanted = name_regex(names(card, read(card))), [fold(w) for w in words]
    files = [p for p in walk_md(root) if p != card and (
        rel(root, p).startswith(("raw/sessions/", "journal/")) or is_meeting(rel(root, p))
        or (p.parent.parent == root and p.parent.name in ("decisions", "entities", "projects", "profile")))]
    out = []
    for f in sorted(files, key=lambda p: (p.name[:4].isdigit(), p.name), reverse=True):
        lines = strip_auto_block(read(f)).splitlines()
        named = [n for n, line in enumerate(lines) if rx.search(fold(line))]
        # With words, the passage may follow the name by a few lines (minutes, a dialogue).
        near = sorted({m for n in named for m in range(n, min(n + (4 if wanted else 1), len(lines)))})
        hit = next((n for n in near if lines[n].strip()
                    and (not wanted or any(w in fold(lines[n]) for w in wanted))), None)
        if hit is not None:
            out.append((f.stem, lines[hit].strip()[:400]))
    old = history_path(root, card)
    if wanted and old.is_file():
        out += [(old.stem, line.strip()[:400]) for line in read(old).splitlines()
                if any(w in fold(line) for w in wanted)]
    return out


def show(root: Path, name: str, words: list[str]) -> str:
    card = resolve(root, name)
    text = strip_auto_block(read(card)).strip()
    if words:
        wanted = [fold(w) for w in words]
        text = "\n".join(line for line in text.splitlines() if line.strip()
                         and any(w in fold(line) for w in wanted)) or "(rien dans la fiche)"
    out = [f"# {rel(root, card)}", text]
    found = mentions(root, card, words)
    if found:
        out += ["", f"# Ailleurs ({len(found)})", *[f"- [[{src}]] {line}" for src, line in found[:MAX_HITS]]]
        if len(found) > MAX_HITS:
            out.append(f"… {len(found) - MAX_HITS} autres : préciser avec des mots")
    return "\n".join(out)


# ----------------------------------------------------------------- write ---

def section_for(text: str, wanted: str) -> str:
    """The section a dated line goes to on this card (anything unexpected lands in the observations)."""
    return wanted if wanted in (PERSON_SECTIONS if is_person(text) else OTHER_SECTIONS) else "observations"


def add(root: Path, name: str, word: str, fact: str, source: str = "", day: dt.date | None = None) -> str:
    card = resolve(root, name)
    text, today = read(card), dt.date.today()
    if parse_frontmatter(text).get("status") == "stable":
        raise BrainError(f"{rel(root, card)} est relue (status: stable) : dépose une proposition dans inbox/proposals/")
    fact = clean_fact(fact)
    if not fact:
        raise BrainError("texte vide")
    section = section_for(text, WORDS[word])
    line = f"- {day or today} — {fact}" + (f" (preuve : [[{source}]])" if source else "")
    card.write_text(set_field(append_under_section(text, SECTIONS[section], line), "updated", today.isoformat()),
                    encoding="utf-8")
    return f"{rel(root, card)} · {SECTIONS[section][0][3:]} : {line[2:]}"


def render_new(name: str, kind: str, description: str, aliases: list[str], day: dt.date, today: dt.date,
               auto: bool = False) -> str:
    heads = ("## En ce moment", "## À savoir", "## Histoires") if kind == "person" else ("## Repères",)
    return "\n".join([
        "---", "type: entity", f"kind: {kind}", f"description: {yq(description)}", f"created: {day}",
        f"updated: {today}", "status: active", f"aliases: [{', '.join(yq(a) for a in aliases)}]", 'url: ""',
        *(["auto_applied: true"] if auto else []), "---",
        f"# {name}", "", "## En bref", description, "", *[x for h in heads for x in (h, "")],
        "## Relations", "", "## Observations", "",
    ])


def new(root: Path, name: str, description: str, aliases: list[str], kind: str = "person") -> Path:
    slug, taken = slugify(name), all_names(root)
    known = alias_map(root, taken)
    if not slug:
        raise BrainError("nom vide")
    if slug in taken or slug in known:
        raise BrainError(f"« {name} » existe déjà : {known.get(slug, slug)}")
    path, today = root / "entities" / f"{slug}.md", dt.date.today()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as fh:
        fh.write(render_new(name, kind, description, aliases, today, today))
    return path


# ---------------------------------------------------------------- health ---

def problems(root: Path) -> list[tuple[str, str]]:
    """Cards a reader could not use: no summary, or a hub too long to be read."""
    out = []
    for p in curated(root).values():
        text = read(p)
        fm = parse_frontmatter(text)
        hub = p.parent.name == "projects" and fm.get("type") == "project"
        if fm.get("status") in ("archived", "done") or not (hub or is_person(text)):
            continue
        if not section_body(text, SECTIONS["en_bref"]):
            out.append((rel(root, p), "« En bref » vide"))
        if hub and not section_body(text, SECTIONS["ou_on_en_est"]):
            out.append((rel(root, p), "« Où on en est » vide"))
        count = len(strip_auto_block(text).split())
        if hub and count > MAX_HUB_WORDS:
            out.append((rel(root, p), f"{count} mots : hub à alléger"))
    return out
