"""Configuration: load ~/.config/2brain/config.toml, validate it, edit it in place."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import socket
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
SCAFFOLD_DIR = ENGINE_DIR.parent
EXAMPLE_CONFIG = SCAFFOLD_DIR / "config.example.toml"
TEMPLATE_DIR = SCAFFOLD_DIR / "template"


class BrainError(Exception):
    """User-facing error: the CLI prints it without a traceback."""


@dataclass
class Sync:
    mode: str = "git"
    history_host: str = ""
    remote: str = ""


@dataclass
class Llm:
    base_url: str = ""
    model: str = ""
    api_key_env: str = "BRAIN_LLM_API_KEY"
    max_tokens: int = 8000

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)


@dataclass
class Notify:
    kind: str = "none"
    ntfy_topic_url: str = ""
    telegram_token_env: str = "BRAIN_TELEGRAM_TOKEN"
    telegram_chat_id: str = ""
    command: str = ""


@dataclass
class Dream:
    hour: int = 4
    day_start: str = "04:00"
    max_actions: int = 25
    quiet_minutes: int = 10
    quiet_cap_minutes: int = 60
    quarantine_days: int = 7


@dataclass
class Sources:
    chat_command: str = ""


SECTIONS = {"sync": Sync, "llm": Llm, "notify": Notify, "sources": Sources, "dream": Dream}
OBSOLETE = {"dream.review_days"}  # still in the config files of older installs: ignored
CHOICES = {"sync.mode": ("git", "external"), "notify.kind": ("none", "ntfy", "telegram", "command")}


@dataclass
class Config:
    owner: str = ""
    lang: str = "fr"
    brain_dir: str = "~/brain"
    sync: Sync = field(default_factory=Sync)
    llm: Llm = field(default_factory=Llm)
    notify: Notify = field(default_factory=Notify)
    sources: Sources = field(default_factory=Sources)
    dream: Dream = field(default_factory=Dream)

    @property
    def root(self) -> Path:
        return Path(os.path.abspath(expand(self.brain_dir)))

    @property
    def day_start_time(self) -> dt.time:
        return dt.time.fromisoformat(self.dream.day_start)

    @property
    def history_git_dir(self) -> Path:
        if self.sync.mode == "git":
            return self.root / ".git"
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        return Path(base) / "2brain" / "history.git"

    def is_history_host(self) -> bool:
        """True when this machine is `sync.history_host` (an empty value designates every machine)."""
        want = self.sync.history_host.strip().lower().split(".")[0]
        return not want or want == hostname()


def expand(path: str) -> str:
    return os.path.expandvars(os.path.expanduser(path.strip()))


def hostname() -> str:
    """Short, lowercase machine name (override with BRAIN_HOST)."""
    name = os.environ.get("BRAIN_HOST") or socket.gethostname()
    return name.split(".")[0].lower()


def config_path() -> Path:
    if os.environ.get("BRAIN_CONFIG"):
        return Path(expand(os.environ["BRAIN_CONFIG"]))
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "2brain" / "config.toml"


def load(path: Path | None = None) -> Config:
    path = path or config_path()
    data = {}
    if path.is_file():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise BrainError(f"{path} : TOML invalide ({e})") from e
    load_secrets(path.parent / "secrets.env")
    return from_dict(data)


def load_secrets(path: Path) -> None:
    """Export KEY=VALUE lines of secrets.env (timers do not inherit the shell environment)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().removeprefix("export ").strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def from_dict(data: dict) -> Config:
    cfg = Config()
    for key, value in data.items():
        if key in SECTIONS:
            if not isinstance(value, dict):
                raise BrainError(f"[{key}] doit être une table TOML")
            for sub, sub_value in value.items():
                if f"{key}.{sub}" in OBSOLETE:
                    continue
                _assign(getattr(cfg, key), f"{key}.{sub}", sub_value)
        else:
            _assign(cfg, key, value)
    validate(cfg)
    return cfg


def _assign(obj, label: str, value) -> None:
    name = label.rsplit(".", 1)[-1]
    known = {f.name for f in fields(obj)} - set(SECTIONS)
    if name not in known:
        raise BrainError(f"clé de configuration inconnue : {label}")
    default = getattr(obj, name)
    if isinstance(default, int) and (isinstance(value, bool) or not isinstance(value, int)):
        raise BrainError(f"{label} doit être un entier")
    if isinstance(default, str) and not isinstance(value, str):
        raise BrainError(f"{label} doit être une chaîne")
    setattr(obj, name, value)


def validate(cfg: Config) -> None:
    for label, allowed in CHOICES.items():
        value = get_value(cfg, label)
        if value not in allowed:
            raise BrainError(f"{label} = {value!r} : valeurs possibles {', '.join(allowed)}")
    try:
        dt.time.fromisoformat(cfg.dream.day_start)
    except ValueError as e:
        raise BrainError(f"dream.day_start = {cfg.dream.day_start!r} : format HH:MM attendu") from e
    if not 0 <= cfg.dream.hour <= 23:
        raise BrainError("dream.hour doit être entre 0 et 23")
    for name in ("max_actions", "quiet_minutes", "quiet_cap_minutes", "quarantine_days"):
        if getattr(cfg.dream, name) < 0:
            raise BrainError(f"dream.{name} doit être positif")


def get_value(cfg: Config, key: str):
    obj = cfg
    for part in key.split("."):
        if not hasattr(obj, part) or part.startswith("_"):
            raise BrainError(f"clé de configuration inconnue : {key}")
        obj = getattr(obj, part)
    return obj


def keys() -> list[str]:
    out = [f.name for f in fields(Config) if f.name not in SECTIONS]
    for section, cls in SECTIONS.items():
        out += [f"{section}.{f.name}" for f in fields(cls)]
    return out


# ------------------------------------------------------------ in-place edits ---

def set_values(path: Path, pairs: list[str]) -> None:
    """Apply `key=value` pairs to the config file (created from config.example.toml), keeping comments."""
    text = path.read_text(encoding="utf-8") if path.is_file() else EXAMPLE_CONFIG.read_text(encoding="utf-8")
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        key = key.strip()
        if not sep or key not in keys():
            raise BrainError(f"attendu clé=valeur avec une clé connue : {pair!r}")
        text = _set_line(text, key, _encode(key, raw))
    try:
        from_dict(tomllib.loads(text))
    except tomllib.TOMLDecodeError as e:
        raise BrainError(f"configuration invalide après modification : {e}") from e
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _encode(key: str, raw: str) -> str:
    default = get_value(Config(), key)
    if isinstance(default, int):
        if not re.fullmatch(r"-?\d+", raw.strip()):
            raise BrainError(f"{key} doit être un entier : {raw!r}")
        return str(int(raw))
    return json.dumps(raw, ensure_ascii=False)


def _set_line(text: str, key: str, value: str) -> str:
    section, _, name = key.rpartition(".")
    lines = text.splitlines()
    current, anchor = "", (-1 if not section else None)
    key_re = re.compile(rf"^(\s*{re.escape(name)}\s*=\s*)(.*)$")
    for i, line in enumerate(lines):
        header = re.match(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$", line)
        if header:
            current = header.group(1).strip()
            if current == section:
                anchor = i
            continue
        if current != section:
            continue
        m = key_re.match(line)
        if m:
            lines[i] = m.group(1) + value + _trailing_comment(m.group(2))
            return "\n".join(lines) + "\n"
        if line.strip() and not line.lstrip().startswith("#"):
            anchor = i
    if anchor is None:
        lines += ["", f"[{section}]", f"{name} = {value}"]
    else:
        lines.insert(anchor + 1, f"{name} = {value}")
    return "\n".join(lines) + "\n"


def _trailing_comment(rest: str) -> str:
    """Return the whitespace + `# comment` that follows a TOML value, if any."""
    i = 0
    if rest.startswith('"'):
        i = 1
        while i < len(rest) and rest[i] != '"':
            i += 2 if rest[i] == "\\" else 1
        i += 1
    elif rest.startswith("'"):
        i = rest.find("'", 1) + 1
    j = rest.find("#", i)
    if j < 0:
        return ""
    while j > i and rest[j - 1] in " \t":
        j -= 1
    return rest[j:]
