"""History repository: the brain's own git repo (`sync.mode = git`) or a shadow git outside it."""
from __future__ import annotations

import datetime as dt
import fcntl
import os
import subprocess
import time
from collections import defaultdict
from contextlib import contextmanager

import index
from config import TEMPLATE_DIR, BrainError, Config, hostname
from vault import copy_template, repair_frontmatter

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
EXCLUDE_START = "# >>> 2brain (bloc géré par brain)"
EXCLUDE_END = "# <<< 2brain"
HEAVY_EXTENSIONS = (
    "png", "jpg", "jpeg", "gif", "webp", "heic", "tif", "tiff", "psd", "ai",
    "blend", "fbx", "obj", "stl", "glb", "gltf", "3mf", "step", "stp",
    "zip", "7z", "rar", "tar", "gz", "tgz", "xz", "iso", "dmg", "mp4", "mov", "mkv",
)
DELIVERABLE_DIRS = ("projects/*/reports", "profile/reports")
# Hooks and signing never run for automatic commits; gc/maintenance stay in the foreground so a
# systemd oneshot service does not kill them half-way.
GIT_OPTS = ("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "gc.auto=1000",
            "-c", "gc.autoDetach=false", "-c", "maintenance.autoDetach=false")
NETWORK_TIMEOUT = 120
# Diff hunks made only of these lines are the dream's own noise (auto:links blocks, `updated:` bumps).
# git matches each line with its newline under REG_NEWLINE: a blank line is "^\n", never "^$".
DIFF_IGNORE = (
    r"^updated: [0-9-]*$", "^\n", r"^## R.*seau \(auto\)$", r"^<!-- /?auto:links -->$",
    r"^- \*\*[^*]+\*\* :( \[\[.*)?$", r"^  - \[\[[^]]+\]\] : ",
)


class LockBusy(BrainError):
    """Another `brain commit` or the dream holds the history lock."""


def default_excludes() -> list[str]:
    any_case = lambda ext: "".join(f"[{c.lower()}{c.upper()}]" if c.isalpha() else c for c in ext)
    lines = ["index.md", ".obsidian/workspace*.json", ".obsidian/cache", ".trash/"]
    for folder in DELIVERABLE_DIRS:
        lines += [f"{folder}/**/*.{any_case(ext)}" for ext in HEAVY_EXTENSIONS]
    return lines


class History:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.root = cfg.root
        self.git_dir = cfg.history_git_dir

    def run(self, *args: str, check: bool = True, timeout: float | None = None) -> subprocess.CompletedProcess:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        cmd = ["git", *GIT_OPTS, f"--git-dir={self.git_dir}", f"--work-tree={self.root}", *args]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=self.root, timeout=timeout)
        except subprocess.TimeoutExpired:
            res = subprocess.CompletedProcess(cmd, 124, "", f"délai dépassé ({timeout:.0f} s)")
        if check and res.returncode != 0:
            raise BrainError(f"git {' '.join(args[:2])} : {(res.stderr or res.stdout).strip()[:500]}")
        return res

    def git(self, *args: str) -> str:
        return self.run(*args).stdout

    def exists(self) -> bool:
        return (self.git_dir / "HEAD").is_file()

    def has_commits(self) -> bool:
        return self.exists() and self.run("rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0

    def has_remote(self) -> bool:
        return self.run("remote", "get-url", "origin", check=False).returncode == 0

    def ensure(self) -> None:
        """Create the repository if needed and (re)apply identity, gc and default excludes."""
        if not self.exists():
            if self.cfg.sync.mode == "git":
                subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
            else:
                self.git_dir.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.git_dir)], check=True)
                self.git("config", "core.bare", "false")
                self.git("config", "core.worktree", str(self.root))
        if self.cfg.sync.mode == "external" or not self.run("config", "user.email", check=False).stdout.strip():
            self.git("config", "user.name", "2brain")
            self.git("config", "user.email", f"2brain@{hostname()}")
        self.git("config", "gc.auto", "1000")
        self._write_excludes()
        if self.cfg.sync.mode == "git" and self.cfg.sync.remote and not self.has_remote():
            self.git("remote", "add", "origin", self.cfg.sync.remote)

    def _write_excludes(self) -> None:
        path = self.git_dir / "info" / "exclude"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        if EXCLUDE_START in text:
            head, _, rest = text.partition(EXCLUDE_START)
            text = head + rest.partition(EXCLUDE_END)[2].lstrip("\n")
        block = "\n".join([EXCLUDE_START, *default_excludes(), EXCLUDE_END])
        new = (text.rstrip("\n") + "\n\n" if text.strip() else "") + block + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_text(encoding="utf-8") != new:
            path.write_text(new, encoding="utf-8")

    @contextmanager
    def locked(self, timeout: float):
        """Exclusive lock shared by `brain commit` and the dream (raises LockBusy when busy)."""
        self.git_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.git_dir / "brain.lock", os.O_CREAT | os.O_RDWR, 0o600)
        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise LockBusy("verrou de l'historique occupé (un commit ou le rêve tourne)") from None
                    time.sleep(1)
            yield
        finally:
            os.close(fd)

    def commit_all(self, message: str) -> int:
        """Stage everything and commit; returns the number of committed paths."""
        self.git("add", "-A")
        staged = self.git("diff", "--cached", "--name-only").splitlines()
        if staged:
            self.git("commit", "-q", "--no-verify", "-m", message)
        return len(staged)

    def head(self) -> str:
        return self.run("rev-parse", "--short", "HEAD", check=False).stdout.strip()

    def sync_remote(self) -> str:
        """`pull --rebase` then push; network failures only warn, conflicts abort and raise."""
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        if self.run("fetch", "-q", "origin", check=False, timeout=NETWORK_TIMEOUT).returncode != 0:
            return "remote injoignable : push au prochain passage"
        if self.run("rev-parse", "--verify", "-q", f"origin/{branch}", check=False).returncode == 0:
            # --autostash: an agent may write a note between our commit and the rebase.
            if self.run("rebase", "-q", "--autostash", f"origin/{branch}", check=False).returncode != 0:
                self.run("rebase", "--abort", check=False)
                raise BrainError(
                    f"conflit en rebasant sur origin/{branch} : résous-le à la main "
                    f"(git -C {self.root} pull --rebase), puis relance `brain commit`"
                )
        push = self.run("push", "-q", "origin", f"HEAD:refs/heads/{branch}", check=False, timeout=NETWORK_TIMEOUT)
        if push.returncode != 0:
            return "push refusé ou remote injoignable : nouvel essai au prochain passage"
        return "synchronisé avec origin"

    def changes(self, since: dt.datetime, until: dt.datetime) -> dict[str, set[str]]:
        """path → git status letters (A, M, D) of the commits made in [since, until[."""
        if not self.has_commits():
            return {}
        out = self.git("log", f"--since={since.isoformat()}", f"--until={until.isoformat()}",
                       "--name-status", "--no-renames", "--format=")
        status: dict[str, set[str]] = defaultdict(set)
        for line in out.splitlines():
            if "\t" in line:
                letters, path = line.split("\t", 1)
                status[path].add(letters[0])
        return status

    def commit_before(self, when: dt.datetime) -> str:
        if not self.has_commits():
            return EMPTY_TREE
        return self.git("rev-list", "-1", f"--before={when.isoformat()}", "HEAD").strip() or EMPTY_TREE

    def diff(self, base: str, head: str, excludes: list[str], stat: bool = False) -> str:
        args = ["--stat=120"] if stat else ["-U1", "--no-color"]
        ignore = [f"-I{regex}" for regex in DIFF_IGNORE]
        return self.git("diff", *args, *ignore, base, head, "--", ".", *(f":(exclude){e}" for e in excludes))

    def last_change(self) -> float:
        """Latest mtime among tracked and untracked (non-ignored) files, outside generated state."""
        out = self.git("ls-files", "-z", "-c", "-o", "--exclude-standard")
        latest = 0.0
        for path in filter(None, out.split("\0")):
            if path == "index.md" or path.startswith("_meta/state/"):
                continue
            try:
                latest = max(latest, (self.root / path).stat().st_mtime)
            except OSError:
                continue
        return latest

    def gc(self) -> None:
        self.run("gc", "--auto", "--quiet", check=False)


def _network_git(*args: str, timeout: float = NETWORK_TIMEOUT) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"délai dépassé ({timeout:.0f} s)")


def create_brain(cfg: Config) -> str:
    """Create a missing (or empty) brain: clone the git remote when it already has history,
    otherwise copy the template. In external mode only the history host may create it."""
    root = cfg.root
    if cfg.sync.mode == "external" and not cfg.is_history_host():
        raise BrainError(f"{root} n'existe pas encore : attends que la synchro l'apporte depuis "
                         f"{cfg.sync.history_host}, puis relance")
    if cfg.sync.mode == "git" and cfg.sync.remote:
        heads = _network_git("ls-remote", "--heads", cfg.sync.remote)
        if heads.returncode != 0:
            raise BrainError(f"remote injoignable ({cfg.sync.remote}) : {heads.stderr.strip()[:300]}")
        if heads.stdout.strip():
            root.parent.mkdir(parents=True, exist_ok=True)
            clone = _network_git("clone", "-q", cfg.sync.remote, str(root), timeout=10 * NETWORK_TIMEOUT)
            if clone.returncode != 0:
                raise BrainError(f"git clone : {clone.stderr.strip()[:300]}")
            return f"cerveau cloné depuis {cfg.sync.remote} : {root}"
    copy_template(TEMPLATE_DIR, root, cfg.owner)
    return f"cerveau créé : {root}"


def commit_cycle(cfg: Config, hist: History, message: str = "", lock: bool = True) -> str:
    """Repair union merges, regenerate index.md, commit, sync the remote (git mode), gc."""
    if cfg.sync.mode == "external" and not cfg.is_history_host():
        return f"historique tenu par {cfg.sync.history_host} : rien à faire ici"
    if not cfg.root.is_dir():
        raise BrainError(f"cerveau introuvable : {cfg.root} (lance ./install.sh ou `brain init`)")
    hist.ensure()
    if not lock:
        return _commit(cfg, hist, message)
    try:
        with hist.locked(timeout=30):
            return _commit(cfg, hist, message)
    except LockBusy:
        return "un autre commit ou le rêve tient le verrou : passage ignoré"


def _commit(cfg: Config, hist: History, message: str) -> str:
    stamp = f"{dt.datetime.now():%Y-%m-%dT%H:%M} {hostname()}"
    repair_frontmatter(cfg.root)
    index.build(cfg.root)
    count = hist.commit_all(message or f"auto {stamp}")
    report = [f"{count} fichier(s) commité(s)" if count else "rien à commiter"]
    if cfg.sync.mode == "git" and hist.has_remote():
        report.append(hist.sync_remote())
        if repair_frontmatter(cfg.root):
            hist.commit_all(f"réparation du frontmatter après fusion {stamp}")
            report.append(hist.sync_remote())
        index.build(cfg.root)
    hist.gc()
    return " ; ".join(report)
