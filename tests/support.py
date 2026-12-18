"""Shared test helpers: puts engine/ on sys.path, builds temporary brains, isolates HOME and git."""
import datetime as dt
import os
import sys
from pathlib import Path
from unittest import mock

SCAFFOLD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCAFFOLD / "engine"))

import vault  # noqa: E402

DAY = dt.date(2026, 3, 4)


def make_brain(tmp) -> Path:
    root = Path(tmp) / "brain"
    vault.copy_template(SCAFFOLD / "template", root, "Test", DAY)
    return root


def isolated_env(tmp):
    """Temporary HOME, no user or system git config, fixed machine name."""
    home = Path(tmp) / "home"
    home.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "BRAIN_", "GIT_"))}
    env.update(HOME=str(home), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", BRAIN_HOST="machine-test")
    return mock.patch.dict(os.environ, env, clear=True)


def git_dates(when: dt.datetime):
    stamp = when.astimezone().isoformat()
    return mock.patch.dict(os.environ, {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def snapshot(root: Path) -> dict[str, str]:
    return {vault.rel(root, p): p.read_text(encoding="utf-8") for p in vault.walk(root)}


def lesson(rule: str, scope: str = "global", status: str = "active", review_by: str = "2026-05-01",
           last_validated: str = "2026-03-01", embedded_in: str = "[]") -> str:
    return f"""---
type: lesson
description: "{rule}"
created: 2026-03-01
updated: 2026-03-01
status: {status}
scope: {scope}
applies_when: "situation de test"
rule: "{rule}"
evidence: []
last_validated: {last_validated}
review_by: {review_by}
quarantine_until: ""
embedded_in: {embedded_in}
---
# {rule}

## Preuves
"""
