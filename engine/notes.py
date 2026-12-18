"""Note-level text helpers: frontmatter, slugs, wiki links, sections, dated facts."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import unicodedata
from collections.abc import Callable

FM_RE = re.compile(r"^---\n(.*?)\n---[ \t]*(?:\n|$)", re.S)
KV_RE = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*)$")
# [[target#anchor|label]] ; `\|` is the escaped pipe used inside Markdown tables.
LINK_RE = re.compile(r"\[\[([^\]|#^\n]+?)(#[^\]|\n]*)?(\\?\|[^\]\n]*)?\]\]")
CODE_RE = re.compile(r"(```.*?```|`[^`\n]*`)", re.S)
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# A leading date followed by a dash used as a separator ("2026-01-02 — x", "2026-01-02 - x"),
# never a dated identifier ("2026-01-02-1030-host-agent", "2026-01-02-postgres-18").
FACT_DATE_RE = re.compile(r"^(?:-\s*)?\d{4}-\d{2}-\d{2}(?:\s*[—–]|\s+-)\s*")
PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")

AUTO_HEADING = "## Réseau (auto)"
AUTO_START = "<!-- auto:links -->"
AUTO_END = "<!-- /auto:links -->"
AUTO_BLOCK_RE = re.compile(
    rf"\n*{re.escape(AUTO_HEADING)}\n{re.escape(AUTO_START)}.*?{re.escape(AUTO_END)}\n?", re.S
)


# ----------------------------------------------------------------- slugs ---

def slugify(text: str, max_len: int = 80) -> str:
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:max_len].strip("-")


def is_slug(text: str) -> bool:
    return bool(SLUG_RE.match(text))


def sha(text: str) -> str:
    """Fingerprint of a note's content (undo restores a file only if it still has this content)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_date(value) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value).strip())
    except ValueError:
        return None


# ----------------------------------------------------------- frontmatter ---

def strip_comment(value: str) -> str:
    out, quote = [], None
    for i, c in enumerate(value):
        if quote:
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "#" and (i == 0 or value[i - 1] in " \t"):
            break
        out.append(c)
    return "".join(out).strip()


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        return re.sub(r'\\(["\\])', r"\1", inner) if value[0] == '"' else inner
    return value


def parse_value(raw: str):
    raw = strip_comment(raw)
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        parts = re.split(r",\s*(?=(?:[^\"']|\"[^\"]*\"|'[^']*')*$)", inner) if inner else []
        return [unquote(p) for p in parts if p.strip()]
    return unquote(raw)


def split_frontmatter(text: str) -> tuple[str | None, str]:
    m = FM_RE.match(text)
    return (m.group(1), text[m.end():]) if m else (None, text)


def parse_frontmatter(text: str) -> dict:
    """Parse the YAML subset used by notes: scalars, inline lists and dash lists."""
    block, _ = split_frontmatter(text)
    if block is None:
        return {}
    fm: dict = {}
    key = None
    for line in block.splitlines():
        m = KV_RE.match(line)
        if m:
            key = m.group(1)
            raw = strip_comment(m.group(2))
            fm[key] = parse_value(raw) if raw else []
        elif key and line.strip().startswith("- ") and isinstance(fm.get(key), list):
            fm[key].append(unquote(strip_comment(line.strip()[2:])))
    return fm


def as_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    return [str(value)] if value else []


def link_slug(value) -> str:
    """`"[[slug]]"` → `slug` (frontmatter link property)."""
    m = LINK_RE.search(str(value or ""))
    return link_target(m.group(1)) if m else ""


def duplicate_keys(text: str) -> list[str]:
    block, _ = split_frontmatter(text)
    seen: set[str] = set()
    dupes: list[str] = []
    for line in (block or "").splitlines():
        m = KV_RE.match(line)
        if m:
            if m.group(1) in seen and m.group(1) not in dupes:
                dupes.append(m.group(1))
            seen.add(m.group(1))
    return dupes


def repair_duplicate_keys(text: str) -> str:
    """Union merges can duplicate frontmatter keys: keep one entry per key at its first position,
    with the max value for `updated` and the last value otherwise."""
    m = FM_RE.match(text)
    if not m:
        return text
    entries: list[tuple[str | None, list[str]]] = []
    for line in m.group(1).splitlines():
        km = KV_RE.match(line)
        if km:
            entries.append((km.group(1), [line]))
        elif entries and entries[-1][0] and (line[:1] in (" ", "\t") or line.startswith("- ")):
            entries[-1][1].append(line)
        else:
            entries.append((None, [line]))
    variants: dict[str, list[list[str]]] = {}
    for key, block in entries:
        if key:
            variants.setdefault(key, []).append(block)
    if all(len(v) == 1 for v in variants.values()):
        return text
    out: list[str] = []
    done: set[str] = set()
    for key, block in entries:
        if key is None:
            out += block
        elif key not in done:
            done.add(key)
            options = variants[key]
            if key == "updated":
                out += max(options, key=lambda b: unquote(strip_comment(b[0].split(":", 1)[1])))
            else:
                out += options[-1]
    return text[: m.start(1)] + "\n".join(out) + text[m.end(1):]


def set_field(text: str, key: str, value: str) -> str:
    """Set a top-level scalar (`value` already YAML-encoded) on every occurrence of the key
    (the parser keeps the last one); append it if absent."""
    m = FM_RE.match(text)
    if not m:
        return text
    block = m.group(1)
    pattern = re.compile(rf"^{re.escape(key)}:.*$", re.M)
    if pattern.search(block):
        block = pattern.sub(lambda _: f"{key}: {value}", block)
    else:
        block = f"{block}\n{key}: {value}"
    return text[: m.start(1)] + block + text[m.end(1):]


def yq(value) -> str:
    """YAML double-quoted scalar on one line."""
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def ylinks(slugs) -> str:
    return "[" + ", ".join(f'"[[{s}]]"' for s in slugs) + "]"


def render(text: str, values: dict) -> str:
    """Replace `{{name}}` placeholders in one pass (inserted values are never re-scanned)."""
    return PLACEHOLDER_RE.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)


# ----------------------------------------------------------------- links ---

def link_target(raw: str) -> str:
    """`raw/sessions/x.md` → `x` (Obsidian resolves links by file name)."""
    return raw.strip().rstrip("\\").rsplit("/", 1)[-1].removesuffix(".md")


def linkable_text(text: str) -> str:
    """Text whose links count: frontmatter without YAML comments, then the body, code removed."""
    block, body = split_frontmatter(text)
    head = "\n".join(strip_comment(line) for line in block.splitlines()) if block else ""
    return CODE_RE.sub("", head + "\n" + body)


def raw_links(text: str) -> list[str]:
    return [m.group(1) for m in LINK_RE.finditer(linkable_text(text))]


def extract_links(text: str, strip_auto: bool = False) -> set[str]:
    if strip_auto:
        text = strip_auto_block(text)
    return {t for t in (link_target(r) for r in raw_links(text)) if t}


def rewrite_links(text: str, fn: Callable[[re.Match], str]) -> str:
    """Apply `fn` to every wiki link outside code spans and blocks."""
    parts = CODE_RE.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = LINK_RE.sub(fn, parts[i])
    return "".join(parts)


# -------------------------------------------------------------- sections ---

def strip_auto_block(text: str) -> str:
    return AUTO_BLOCK_RE.sub("", text).rstrip() + "\n"


def append_under_section(text: str, headings: tuple[str, ...], line: str) -> str:
    """Append `line` at the end of the first existing heading (before the auto block), else create it."""
    auto = AUTO_BLOCK_RE.search(text)
    body = text[: auto.start()].rstrip() + "\n" if auto else text
    tail = "\n" + text[auto.start():].lstrip("\n") if auto else ""
    for heading in headings:
        m = re.search(rf"^{re.escape(heading)}[ \t]*$", body, re.M)
        if m:
            nxt = re.search(r"^## ", body[m.end():], re.M)
            end = m.end() + nxt.start() if nxt else len(body)
            before, after = body[:end].rstrip(), body[end:]
            body = before + "\n" + line + ("\n\n" + after.lstrip() if after.strip() else "\n")
            return body + tail
    return body.rstrip() + f"\n\n{headings[0]}\n{line}\n" + tail


# ----------------------------------------------------------------- facts ---

def clean_fact(text: str) -> str:
    """One-line fact without the leading date a model may add (`- 2026-01-02 — …`)."""
    fact = " ".join(str(text).split())
    previous = None
    while fact != previous:
        previous = fact
        fact = FACT_DATE_RE.sub("", fact, count=1).strip()
    return fact


def proof(evidence) -> str:
    return f" (preuves : {', '.join(f'[[{e}]]' for e in evidence)})" if evidence else ""


def fact_line(day: dt.date | str, text: str, evidence=()) -> str:
    return f"- {day} — {clean_fact(text)}{proof(evidence)}"
