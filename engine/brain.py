#!/usr/bin/env python3
"""brain — la commande de 2brain, mémoire persistante en Markdown partagée par tes agents de code."""
import sys

if sys.version_info < (3, 11):
    sys.exit(f"brain : Python 3.11 ou plus récent requis (trouvé {sys.version.split()[0]}).")

import argparse  # noqa: E402
import datetime as dt  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cards  # noqa: E402
import check  # noqa: E402
import config  # noqa: E402
import index  # noqa: E402
import project  # noqa: E402
import session  # noqa: E402
import vault  # noqa: E402
from adapters import notify  # noqa: E402
from config import BrainError  # noqa: E402
from dream import digest, gather, nightly  # noqa: E402
from history import History, commit_cycle, create_brain  # noqa: E402
from notes import link_slug, parse_frontmatter  # noqa: E402

# argparse looks its messages up through the module-level gettext alias `_`: answer in French.
FRENCH = {
    "usage: ": "usage : ",
    "%(heading)s:": "%(heading)s :",
    "positional arguments": "arguments",
    "show this help message and exit": "affiche cette aide",
    "%(prog)s: error: %(message)s\n": "%(prog)s : erreur : %(message)s\n",
    "the following arguments are required: %s": "arguments obligatoires manquants : %s",
    "invalid choice: %(value)r (choose from %(choices)s)": "choix invalide : %(value)r (possibles : %(choices)s)",
    "unrecognized arguments: %s": "arguments inconnus : %s",
    "expected one argument": "une valeur est attendue",
    "expected at least one argument": "au moins une valeur est attendue",
    "argument %(argument_name)s: %(message)s": "argument %(argument_name)s : %(message)s",
    "invalid %(type)s value: %(value)r": "valeur invalide : %(value)r",
}
argparse._ = lambda message: FRENCH.get(message, message)


def brain_root(cfg: config.Config) -> Path:
    if not cfg.root.is_dir():
        raise BrainError(f"cerveau introuvable : {cfg.root} (lance ./install.sh ou `brain init`)")
    return cfg.root


def cmd_init(args) -> int:
    cfg = config.load()
    root = cfg.root
    if not root.exists() or vault.is_empty_dir(root):
        print(create_brain(cfg))
    elif not (root / "START.md").is_file():
        raise BrainError(f"{root} existe mais ne contient pas START.md : rien copié (choisis un autre dossier)")
    else:
        print(f"cerveau existant conservé : {root}")
    if cfg.sync.mode == "git" or cfg.is_history_host():
        print(f"historique : {commit_cycle(cfg, History(cfg), message='init')}")
    else:
        print(f"historique et index tenus par {cfg.sync.history_host} (sync.history_host)")
    return 0


def cmd_config(args) -> int:
    path = config.config_path()
    if args.action == "set":
        config.set_values(path, args.pairs)
        print(f"{path} mis à jour")
        return 0
    cfg = config.load()
    if args.action == "get":
        print(cfg.root if args.key == "brain_dir" else config.get_value(cfg, args.key))
        return 0
    print(f"# {path}" + ("" if path.is_file() else " (absent : valeurs par défaut)"))
    for key in config.keys():
        print(f"{key} = {config.get_value(cfg, key)!r}")
    return 0


def cmd_index(args) -> int:
    root = brain_root(config.load())
    print("index.md régénéré" if index.build(root) else "index.md déjà à jour")
    return 0


def cmd_check(args) -> int:
    cfg = config.load()
    report = check.run(brain_root(cfg))
    print(check.format_report(report))
    if cfg.llm.enabled and cfg.notify.kind == "none":
        print("\nattention : le rêve applique des actions mais notify.kind = none : aucun digest ne te parvient "
              "(brain config set notify.kind=ntfy|telegram|command)", file=sys.stderr)
    return 1 if report.problems else 0


def cmd_project(args) -> int:
    path = args.path or os.getcwd()
    slug = project.resolve(brain_root(config.load()), path)
    if not slug:
        print(f"aucun projet pour {path} (ajoute `cwd:` ou `remote:` à un hub projects/<slug>.md)", file=sys.stderr)
        return 1
    print(slug)
    return 0


def cmd_show(args) -> int:
    print(cards.show(brain_root(config.load()), args.name, args.words))
    return 0


def cmd_add(args) -> int:
    print(cards.add(brain_root(config.load()), args.name, args.section, args.text, args.source, args.date))
    return 0


def cmd_new(args) -> int:
    print(cards.new(brain_root(config.load()), args.name, args.description, args.alias, args.kind))
    return 0


def cmd_people(args) -> int:
    root = brain_root(config.load())
    for p in vault.top_notes(root, "entities"):
        text = vault.read_head(p)
        if cards.is_person(text):
            print(f"- {p.stem} : {parse_frontmatter(text).get('description') or ''}")
    return 0


def cmd_session_new(args) -> int:
    root = brain_root(config.load())
    path = session.new_session(root, args.agent, args.project, args.title)
    slug = link_slug(parse_frontmatter(path.read_text(encoding="utf-8")).get("project"))
    if slug and not (root / "projects" / f"{slug}.md").is_file():
        print(f"attention : projects/{slug}.md n'existe pas (lien vers une note à créer)", file=sys.stderr)
    print(path)
    return 0


def cmd_commit(args) -> int:
    cfg = config.load()
    print(commit_cycle(cfg, History(cfg)))
    return 0


def cmd_dream_run(args) -> int:
    cfg = config.load()
    try:
        nightly.run(cfg, args.day, args.force, args.dry_run, wait=not args.no_wait)
    except Exception as e:
        if not args.dry_run:
            notify.alert(cfg, "Cerveau : échec du rêve", f"brain dream run : {e}")
        raise
    return 0


def cmd_dream_send(args) -> int:
    cfg = config.load()
    brain_root(cfg)
    day = args.day or gather.default_day(dt.datetime.now().astimezone(), cfg.day_start_time)
    print(digest.send(cfg, day, args.dry_run, wait=not args.no_wait))
    return 0


def cmd_dream_undo(args) -> int:
    cfg = config.load()
    brain_root(cfg)
    nightly.undo(cfg, args.day, args.targets, args.dry_run)
    return 0


def cmd_dream_rewire(args) -> int:
    cfg = config.load()
    brain_root(cfg)
    stats = nightly.rewire(cfg, args.dry_run)
    print(f"alias corrigés : {stats['alias_fixed']} · blocs auto:links : {stats['blocks_updated']}/{stats['curated']}")
    return 0


def day_arg(value: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("date AAAA-MM-JJ attendue") from None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="brain", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True, metavar="commande")

    sub.add_parser("init", help="crée le cerveau depuis le gabarit s'il est absent, prépare l'historique") \
        .set_defaults(func=cmd_init)
    c = sub.add_parser("config", help="affiche ou modifie ~/.config/2brain/config.toml")
    c.set_defaults(func=cmd_config, action=None)
    cs = c.add_subparsers(dest="action", metavar="action")
    cs.add_parser("get", help="affiche une valeur (ex. sync.mode)").add_argument("key")
    cs.add_parser("set", help="modifie des valeurs : clé=valeur …").add_argument("pairs", nargs="+")
    sh = sub.add_parser("show", help="fiche d'une personne, d'un projet ou d'une chose, et où on en parle")
    sh.add_argument("name", help="slug, alias, prénom, même mal orthographié")
    sh.add_argument("words", nargs="*", help="ne garder que les passages qui contiennent ces mots")
    sh.set_defaults(func=cmd_show)
    ad = sub.add_parser("add", help="ajoute une ligne datée à une fiche")
    ad.add_argument("name")
    ad.add_argument("section", choices=list(cards.WORDS))
    ad.add_argument("text")
    ad.add_argument("--source", default="", help="slug de la preuve (session, réunion…)")
    ad.add_argument("--date", type=day_arg, help="AAAA-MM-JJ (défaut : aujourd'hui)")
    ad.set_defaults(func=cmd_add)
    ne = sub.add_parser("new", help="crée la fiche d'une personne (ou d'une chose avec --kind)")
    ne.add_argument("name")
    ne.add_argument("description", help="qui c'est et son lien avec toi, en une phrase")
    ne.add_argument("--alias", action="append", default=[], help="autre nom, pseudo (répétable)")
    ne.add_argument("--kind", default="person", choices=cards.ENTITY_KINDS)
    ne.set_defaults(func=cmd_new)
    sub.add_parser("people", help="les gens, une ligne chacun").set_defaults(func=cmd_people)
    sub.add_parser("index", help="régénère index.md").set_defaults(func=cmd_index)
    sub.add_parser("check", help="vérifie frontmatter, nommage, doublons et liens").set_defaults(func=cmd_check)
    pr = sub.add_parser("project", help="affiche le slug du projet d'un dossier (défaut : dossier courant)")
    pr.add_argument("path", nargs="?")
    pr.set_defaults(func=cmd_project)

    s = sub.add_parser("session", help="épisodes de fin de session")
    ss = s.add_subparsers(dest="action", required=True, metavar="action")
    n = ss.add_parser("new", help="crée raw/sessions/AAAA/MM/… depuis le gabarit et affiche son chemin")
    n.add_argument("--agent", required=True, help="claude, codex, gemini, omp…")
    n.add_argument("--project", help="slug du projet (défaut : brain project du dossier courant)")
    n.add_argument("--title", default="", help="titre court de la session")
    n.set_defaults(func=cmd_session_new)

    sub.add_parser("commit", help="index + commit de l'historique (+ pull --rebase et push en mode git)") \
        .set_defaults(func=cmd_commit)

    d = sub.add_parser("dream", help="rêve nocturne : run, send, undo, rewire")
    ds = d.add_subparsers(dest="action", required=True, metavar="action")
    r = ds.add_parser("run", help="consolide la journée (daily, fiches, tissage)")
    r.add_argument("--day", type=day_arg, help="journée AAAA-MM-JJ (défaut : la dernière journée complète)")
    r.add_argument("--force", action="store_true", help="refait la daily si elle existe")
    r.add_argument("--dry-run", action="store_true", help="n'écrit rien ; affiche le prompt s'il y a un LLM")
    r.add_argument("--no-wait", action="store_true", help="n'attend pas que le cerveau soit calme")
    r.set_defaults(func=cmd_dream_run)
    se = ds.add_parser("send", help="envoie le digest du matin")
    se.add_argument("--day", type=day_arg, help="journée AAAA-MM-JJ (défaut : la dernière journée complète)")
    se.add_argument("--dry-run", action="store_true", help="affiche le digest sans l'envoyer")
    se.add_argument("--no-wait", action="store_true", help="n'attend pas la fin du rêve de cette journée")
    se.set_defaults(func=cmd_dream_send)
    u = ds.add_parser("undo", help="annule des actions du rêve : undo AAAA-MM-JJ 2 5 | all")
    u.add_argument("day", type=day_arg)
    u.add_argument("targets", nargs="+", help="numéros d'action ou all")
    u.add_argument("--dry-run", action="store_true")
    u.set_defaults(func=cmd_dream_undo)
    w = ds.add_parser("rewire", help="tissage seul : alias → slug canonique, blocs auto:links")
    w.add_argument("--dry-run", action="store_true")
    w.set_defaults(func=cmd_dream_rewire)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BrainError as e:
        print(f"brain : {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
