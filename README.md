# 2brain-scaffold

Une mémoire persistante en Markdown pour tes agents de code (Claude Code, Codex, Gemini, OMP), partagée par toutes tes machines.
Les agents lisent un seul contrat, `START.md`, et y consignent sessions, décisions, faits et leçons ; un « rêve » nocturne consolide et relie le tout.
Le dossier s'ouvre comme un coffre Obsidian. Ton cerveau naît vide.

## Installer

Linux ou macOS, avec `git` et Python 3.11 ou plus récent :

```bash
git clone https://github.com/arthurnbr/2brain-scaffold.git ~/2brain-scaffold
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
  A["Agents"] -->|lisent| S["START.md → profil → index.md → hub du projet"]
  A -->|écrivent| W["sessions · décisions · faits datés · captures"]
  W --> C["brain commit (15 min) : index + historique git"]
  C --> D["Rêve (4 h) : daily + actions"]
  D --> T["Quarantaine, relecture des leçons, tissage du graphe"]
  T --> N["Digest (8 h 30) : ntfy, Telegram ou commande"]
  N -->|"silence = gardé · brain dream undo"| D
```

## Au quotidien

- `brain project` : le projet du dossier courant (champs `cwd:` et `remote:` des hubs `projects/*.md`).
- `brain session new --agent claude --title "…"` : crée l'épisode de fin de session, que l'agent remplit.
- `brain check` : frontmatter, nommage, doublons et liens.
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
| `dream.*` | heure, début de journée, plafond d'actions, calme attendu, quarantaine (7 j), relecture (60 j) |

## Synchronisation

| `sync.mode` | Le dossier | Historique | Qui commit, qui rêve |
|---|---|---|---|
| `git` | un dépôt git avec un remote privé | ce dépôt (fusion `union` des notes vivantes) | chaque machine commit, `pull --rebase` et `push` ; `history_host` rêve |
| `external` | Syncthing, Dropbox, iCloud… | git hors du dossier, `~/.local/share/2brain/history.git` | seule `history_host` |

Sur une autre machine, relance l'installation avec le même `--history-host` ; en mode git, ajoute `--remote <dépôt-privé>` et le cerveau est cloné. L'historique ignore `index.md` et les binaires lourds des livrables (images, 3D, archives) : en mode git, ces binaires ne passent donc pas d'une machine à l'autre.

## Rêve et annulation

Chaque nuit, `brain dream run` attend que plus personne n'écrive, relit la journée, écrit `journal/AAAA/AAAA-MM-JJ.md` et applique directement jusqu'à 15 faits, notes, liens et classements, chacun avec ses preuves. Leçons et décisions arrivent en quarantaine : actives ou acceptées après 7 jours sans annulation. Les faits sur toi deviennent des propositions dans `inbox/proposals/`. Le rêve relit aussi les leçons arrivées à échéance (prolongées si elles ont servi, retirées sinon) et tisse le graphe. Sans LLM, il fait tout cela sauf la daily et les actions.

Le matin, `brain dream send` envoie le digest : actions numérotées, relectures, quarantaine, nouveaux problèmes. Silence = gardé ; `brain dream undo <jour> <N|all>` défait une action, et garde un fichier modifié depuis.

## FAQ

**Mes notes partent-elles quelque part ?** Seulement vers ton remote git et, la nuit, vers l'API LLM configurée.

**Comment désinstaller ?** `./install.sh --uninstall` retire pointeurs, skill, minuteries et commande ; le cerveau, son historique et la configuration restent.

**Comment lancer les tests ?** `python3 -m unittest discover -s tests`.
