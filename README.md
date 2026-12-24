# 2brain-scaffold

Une mémoire persistante en Markdown pour tes agents de code (Claude Code, Codex, Gemini, OMP), partagée par toutes tes machines.
Les agents lisent un seul contrat, `START.md`, et tiennent **une fiche par personne et par projet** : une synthèse à jour en haut, les histoires et les faits datés dessous. Un « rêve » nocturne relit la journée et remet les fiches à jour.
L'idée : un bon modèle n'a pas besoin de conseils techniques, il a besoin de te connaître, toi, tes projets et les gens autour. Raconte-lui une anecdote sur quelqu'un, il la retrouvera sur sa fiche.
Le dossier s'ouvre comme un coffre Obsidian. Ton cerveau naît vide.

## Installer

Linux ou macOS, avec `git` et Python 3.11 ou plus récent :

```bash
git clone https://github.com/22wap/2brain-scaffold.git ~/2brain-scaffold
cd ~/2brain-scaffold
./install.sh --yes --name "$USER"
```

Le cerveau est créé dans `~/brain` et chaque agent détecté (Claude Code, Codex, Gemini, OMP) lit son `START.md` au démarrage. Sans `--yes`, l'installateur pose quelques questions (prénom, agents, LLM du rêve, synchronisation, notifications) ; `./install.sh --help` liste les options. Garde le dossier cloné : la commande `brain` y vit et `git pull` la met à jour.

Pour essayer sans toucher à ta machine (un HOME de bac à sable n'installe aucune minuterie) :

```bash
SANDBOX=$(mktemp -d)
env -u XDG_CONFIG_HOME -u XDG_DATA_HOME HOME="$SANDBOX" ./install.sh --yes --name Test
```

## Comment ça marche

```mermaid
flowchart LR
  A["Agents"] -->|lisent| S["START.md → profil → index.md → fiche du projet ou de la personne"]
  A -->|écrivent| W["fiches · sessions · décisions · captures"]
  W --> C["brain commit (15 min) : index + historique git"]
  C --> D["Rêve (4 h) : conversations, réunions, sessions → fiches"]
  D --> T["Tissage du graphe, daily"]
  T --> N["Digest (8 h 30) : ntfy, Telegram ou commande"]
  N -->|"silence = gardé · brain dream undo"| D
```

## Au quotidien

- `brain show léa vacances` : la fiche de Léa et tout ce qui parle de vacances avec elle ; prénom, pseudo ou faute de frappe suffisent.
- `brain add léa histoire "…"` : une ligne datée (`histoire`, `moment`, `savoir`, `fait`, `repere`). `brain new "Léa Martin" "amie de lycée" --alias lélé` crée la fiche, `brain people` liste les gens.
- `brain project` : le projet du dossier courant (champs `cwd:` et `remote:` des hubs `projects/*.md`).
- `brain session new --agent claude --title "…"` : crée l'épisode de fin de session, que l'agent remplit.
- `brain check` : frontmatter, nommage, doublons, liens et fiches sans synthèse.
- `brain dream undo 2026-12-17 3` : annule l'action 3 de la nuit (`all` pour toutes).
- Tes propres règles : section « Règles perso » de `START.md`.

## Configuration

`~/.config/2brain/config.toml`, créé depuis [`config.example.toml`](config.example.toml) qui documente chaque clé ; `brain config set clé=valeur` le modifie. Les secrets (clé d'API, jeton Telegram) vont dans `~/.config/2brain/secrets.env`.

| Clés | Rôle |
|---|---|
| `owner`, `brain_dir` | ton prénom, le dossier du cerveau |
| `sync.mode`, `sync.history_host`, `sync.remote` | synchronisation, la seule machine qui rêve, le dépôt privé |
| `llm.base_url`, `llm.model`, `llm.api_key_env` | API compatible OpenAI du rêve (vide : sans LLM) |
| `notify.kind` (+ `ntfy_topic_url`, `telegram_chat_id`, `command`) | où part le digest : `none`, `ntfy`, `telegram`, `command` |
| `sources.chat_command` | commande qui affiche tes conversations avec ton assistant (Telegram, chat…) entre `$BRAIN_SINCE` et `$BRAIN_UNTIL` |
| `dream.*` | heure, début de journée, plafond d'actions, calme attendu, quarantaine des décisions (7 j) |

## Synchronisation

| `sync.mode` | Le dossier | Historique | Qui commit, qui rêve |
|---|---|---|---|
| `git` | un dépôt git avec un remote privé | ce dépôt (fusion `union` des notes vivantes) | chaque machine commit, `pull --rebase` et `push` ; `history_host` rêve |
| `external` | Syncthing, Dropbox, iCloud… | git hors du dossier, `~/.local/share/2brain/history.git` | seule `history_host` |

Sur une autre machine, relance l'installation avec le même `--history-host` ; en mode git, ajoute `--remote <dépôt-privé>` et le cerveau est cloné. L'historique ignore `index.md` et les binaires lourds des livrables (images, 3D, archives) : en mode git, ces binaires ne passent donc pas d'une machine à l'autre.

## Rêve et annulation

Chaque nuit, `brain dream run` attend que plus personne n'écrive, puis relit la journée : conversations avec ton assistant, réunions (fichiers `*reunion*`, `*transcription*`, `*call*`… dans `raw/docs/` ou `projects/<slug>/`), sessions et captures, avec les fiches de tous ceux dont on a parlé. Il écrit `journal/AAAA/AAAA-MM-JJ.md` et applique au plus 25 actions, chacune avec ses preuves. Les gens et les projets passent d'abord ; la technique est plafonnée à 3 actions, les décisions à 2, les notes à 1.

- **Synthèse** : réécrit « En bref », « Où on en est » ou « En ce moment » quand la journée les rend faux ; l'ancien texte reste annulable.
- **Fait** : une ligne datée, anecdotes comprises ; crée au besoin la fiche d'une personne.
- **Le dimanche** : remet au propre les fiches de la semaine et range les vieilles observations des hubs dans leur historique.

Deux choses attendent ton accord : les décisions (acceptées après 7 jours sans annulation) et les préférences (proposées dans `inbox/proposals/`), parce que tous tes agents les suivraient comme des consignes. Sans LLM, seuls le tissage et les fins de quarantaine tournent.

Le matin, `brain dream send` envoie le digest : actions numérotées, rangées par personne et par projet, décisions en quarantaine, nouveaux problèmes. Silence = gardé ; `brain dream undo <jour> <N|all>` défait une action, et garde un fichier modifié depuis.

## Mettre à jour une ancienne installation

`git pull` met la commande à jour, pas les fichiers de ton cerveau. Venant de la version à leçons (avant le 24/12/2026) :

1. Compare `template/START.md` et `template/_meta/templates/` à ceux de ton cerveau, et recopie-les en gardant tes « Règles perso ». Relance `./install.sh` pour la skill.
2. `lessons/` n'est plus lu ni écrit. Garde les règles propres à ton installation dans la section « Repères » de la fiche concernée (`brain add <chose> repere "…"`), puis supprime le dossier.
3. `brain check` liste les fiches sans « En bref » ou « Où on en est ». Demande à un agent de les écrire à partir de `raw/sessions/`.

La clé `dream.review_days` est ignorée, et `brain dream undo` marche toujours sur les anciennes nuits.

## FAQ

**Mes notes partent-elles quelque part ?** Seulement vers ton remote git et, la nuit, vers l'API LLM configurée : conversations et réunions comprises, si tu les branches.

**Comment désinstaller ?** `./install.sh --uninstall` retire pointeurs, skill, minuteries et commande ; le cerveau, son historique et la configuration restent.

**Comment lancer les tests ?** `python3 -m unittest discover -s tests`.
