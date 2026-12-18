"""Digest delivery: none (stdout), ntfy, Telegram, or a shell command that reads stdin."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

from config import BrainError, Config

MAX_CHARS = 4000


def send(cfg: Config, title: str, message: str) -> str:
    n = cfg.notify
    if n.kind == "none":
        print(f"{title}\n\n{message}")
        return "affiché ici (notify.kind = none)"
    if n.kind == "ntfy":
        _ntfy(n.ntfy_topic_url, title, message)
    elif n.kind == "telegram":
        _telegram(os.environ.get(n.telegram_token_env, ""), n.telegram_chat_id, f"{title}\n\n{message}")
    else:
        _command(n.command, title, message)
    return f"envoyé ({n.kind})"


def alert(cfg: Config, title: str, message: str) -> None:
    """Best-effort warning: a failing notifier must not hide the original problem."""
    try:
        send(cfg, title, message[:1000])
    except BrainError as e:
        print(f"brain : alerte non envoyée ({e})", file=sys.stderr)


def _post_json(url: str, payload: dict) -> None:
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response.read()
    except (urllib.error.URLError, TimeoutError) as e:
        raise BrainError(f"notification non envoyée : {e}") from e


def _ntfy(topic_url: str, title: str, message: str) -> None:
    """JSON publishing (UTF-8 safe titles): POST {topic, title, message} to the server root."""
    parts = urllib.parse.urlsplit(topic_url)
    topic = parts.path.strip("/")
    if not parts.scheme or not topic or "/" in topic:
        raise BrainError("notify.ntfy_topic_url doit ressembler à https://ntfy.sh/mon-sujet")
    _post_json(f"{parts.scheme}://{parts.netloc}/", {"topic": topic, "title": title, "message": message[:MAX_CHARS]})


def _telegram(token: str, chat_id: str, text: str) -> None:
    if not token or not chat_id:
        raise BrainError("Telegram : jeton (notify.telegram_token_env) ou notify.telegram_chat_id manquant")
    _post_json(f"https://api.telegram.org/bot{token}/sendMessage",
               {"chat_id": chat_id, "text": text[:MAX_CHARS], "disable_web_page_preview": True})


def _command(command: str, title: str, message: str) -> None:
    if not command:
        raise BrainError("notify.command est vide")
    env = {**os.environ, "BRAIN_NOTIFY_TITLE": title}
    result = subprocess.run(command, shell=True, input=message, text=True, env=env, timeout=120)
    if result.returncode != 0:
        raise BrainError(f"notify.command a échoué (code {result.returncode})")
