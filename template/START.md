---
type: map
description: "Contrat canonique du cerveau : comment lire la mémoire, où et comment écrire, schéma des notes."
created: {{date}}
updated: {{date}}
status: active
---

# START — le contrat du cerveau

Mémoire persistante de {{owner}}, partagée par toutes ses machines et tous ses agents (Claude Code, Codex, Gemini, OMP…).

- **Ce fichier fait foi.** Les fichiers d'instructions des agents (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, skill `2brain`) ne font que pointer ici.
- **Format** : Markdown + frontmatter YAML (§3). Le dossier s'ouvre tel quel comme coffre Obsidian.
- **Langue** : français. Identifiants et code en anglais.
- **Outil** : la commande `brain` (`brain --help`). Les chemins et les commandes `rg` de ce fichier partent de la racine du cerveau (le dossier de ce fichier).
- **Ce qui compte** : {{owner}}, sa vie, sa façon de travailler, ses projets et les gens autour. Chaque personne et chaque projet a UNE fiche : une synthèse à jour en haut, le détail (histoires, faits datés) dessous. Les conseils techniques génériques n'ont pas leur place : un modèle les connaît ou les lit dans le code.
- **Jamais de secret** : on note seulement où il se trouve (ex. `~/.config/2brain/secrets.env`).

## 1. Lire au démarrage (par paliers)

1. Ce fichier.
2. **Toujours** : `profile/owner.md` et `profile/preferences.md`.
3. `index.md` : la carte générée (les gens, projets et alias, table « Dossier → projet », autres entités, notes, décisions en vigueur). Absente ? Lance `brain index`.
4. **Le projet actif** : `brain project` donne le slug du dossier courant ; sinon le nom ou l'alias que cite le propriétaire. Lis `projects/<slug>.md`, « Où on en est » d'abord. Le détail ancien est dans `projects/<slug>/<slug>-historique.md`.
5. **Un nom apparaît** (personne, projet, chose) ? Ouvre sa fiche avant de répondre : `brain show <nom> [mots]`. La commande comprend prénoms, alias et fautes de frappe, puis liste les sessions, dailies et réunions qui en parlent. « Tu te souviens de ce que je t'ai dit sur Léa ? » → `brain show léa <mots>`. Ne réponds jamais « je ne sais pas » sans l'avoir lancée.
6. **À la demande** : suivre les liens `[[slug]]`, chercher (`rg -n '<mot>' --glob '!raw/**'`), remonter à `raw/` pour retrouver la preuve.

Aucun projet trouvé et aucun nommé ? On travaille avec `profile/` seul. On ne devine jamais le projet.

**Décisions** (`decisions/`) : à lire avant de proposer un choix (outil, architecture, process, convention), quand on demande « pourquoi X », ou quand deux notes se contredisent. Une décision `accepted` fait foi tant qu'aucune autre ne la remplace (`superseded_by`). On ne la rouvre pas sans fait nouveau.

## 2. Écrire

Tu as la **permission permanente** d'écrire sans demander quand un déclencheur se produit. On ne garde que le signal : pas d'étapes de routine, pas de sorties de commande.

| Déclencheur | Où | Comment |
|---|---|---|
| **Le propriétaire parle de quelqu'un** (anecdote, projet commun, engagement, nouvelle) | La fiche de la personne, **tout de suite** | `brain add <nom> histoire\|moment\|savoir\|fait "…"`. Une anecdote (`histoire`) garde ses détails. Personne réelle et récurrente sans fiche : `brain new "Prénom Nom" "<qui c'est>" --alias <pseudo>`. Des faits, jamais un jugement ; rien sur la santé ou l'argent d'un tiers. |
| **Le propriétaire parle de lui** (projet de vie, envie, contrainte, façon de travailler) | `profile/owner.md`, `profile/preferences.md` | `brain add owner moment\|savoir\|histoire\|fait "…"` ; une préférence : `brain add preferences fait "…"`. |
| **Fin de session significative** (travail livré, décision, découverte) | `raw/sessions/AAAA/MM/AAAA-MM-JJ-HHMM-<machine>-<agent>.md` | `brain session new --agent <toi> --title "…"` crée le fichier depuis le gabarit et affiche son chemin ; remplis-le, « La vie et les gens » compris. Un fichier par session, **jamais modifié ensuite** : c'est la matière première du rêve. |
| **Décision** du propriétaire qui oriente un projet, sa vie ou ses agents (pas un choix d'implémentation) | `decisions/AAAA-MM-JJ-<slug>.md` | Gabarit `decision`. `accepted` si elle est dite explicitement, sinon `proposed`. Si elle en remplace une : `supersedes` dans la nouvelle, `superseded_by` + `status: superseded` dans l'ancienne. Ajoute le lien dans le hub du projet (« Décisions en vigueur »). |
| **Fait durable** (URL, version, machine, contrainte, préférence) | La note de la chose : `entities/`, `projects/` ou `profile/` | Une ligne datée sous `## Observations` : `- AAAA-MM-JJ — le fait`. Fait périmé : le barrer (`~~…~~`) et ajouter la nouvelle ligne. Mets à jour `updated:`. |
| **Piège** propre à l'installation, qu'un bon modèle ne peut ni deviner ni lire dans le code | L'`AGENTS.md` du dépôt s'il ne concerne qu'un dépôt ; sinon « Repères » de la fiche | `brain add <nom> repere "…"`. Un conseil générique ne s'écrit nulle part. |
| **Ressource étudiée** (doc, article, spec, code) | `sources/<slug>.md` et `notes/<these>.md` | Gabarits `source` et `note`. Original immuable dans `raw/docs/`. Découpage : §3.4. |
| **Livrable** (rapport, export, analyse) | `projects/<slug>/reports/` (global : `profile/reports/`) | Frontmatter `type: deliverable`. |
| **Capture en vrac** (idée, lien à traiter) | `inbox/AAAA-MM-JJ-HHMM-<slug>.md` | Le rêve la range. |
| Jetable (brouillons, sorties intermédiaires) | Hors du cerveau | Jamais ici, jamais dans un dépôt de code. |

**Règles d'écriture**

- **Le haut de fiche se réécrit, le dessous s'ajoute** : « En bref », « Où on en est » et « En ce moment » sont des synthèses, on les remplace quand elles deviennent fausses. « Histoires » et « Observations » ne s'effacent pas. Une note `status: stable` ne se réécrit pas : on dépose une proposition dans `inbox/proposals/` (gabarit `proposal`).
- **Ne jamais modifier** `raw/`, `journal/` (écrit par le rêve), `index.md` (généré), ni une décision `accepted` (sauf pour la passer en `superseded`).
- **Lier la première mention** de chaque projet, entité ou concept avec son slug canonique (`[[slug]]`), jamais un alias, même si la note n'existe pas encore : c'est permis, `brain check` les liste à part. Une entité importante sans note : la créer (gabarit `entity`).
- **Fin de session** : annonce le récap (« je consigne dans le cerveau : … »), puis écris-le.

## 3. Schéma

### 3.1 Où va quoi

```
START.md        ce contrat
index.md        carte générée (ne pas éditer)
profile/        noyau toujours chargé : owner.md, preferences.md ; reports/ = livrables globaux
inbox/          captures en vrac ; proposals/ = propositions à valider (note stable, profil)
journal/AAAA/   daily (AAAA-MM-JJ), weekly (AAAA-Www), monthly (AAAA-MM) : écrits par le rêve
raw/            IMMUABLE : sessions/AAAA/MM/ (épisodes), docs/ (originaux), inbox/ (captures rangées)
decisions/      une décision par fichier, chaîne supersedes / superseded_by
projects/       hubs <slug>.md (projets et domaines de vie) ; <slug>/<slug>-historique.md ; <slug>/reports/ = livrables
entities/       une fiche par personne (gabarit person), société, service, outil, machine, agent (gabarit entity)
notes/          savoir durable : une thèse par note (concept, how-to, référence)
sources/        notes de lecture : une par ressource (dossier si longue)
maps/           cartes de domaine (sommaire d'un sujet)
_meta/          templates/ (gabarits), state/ (état du rêve, ne pas éditer)
```

Un **dossier** dit la *nature* d'une note, jamais son sujet. Un **lien** dit une relation. Une **propriété** porte ce qu'on interroge. Un **tag** n'est qu'un état temporaire (`#a-trier`, `#a-verifier`). Pas de dossier « archives » : on passe la note en `status: archived`.

### 3.2 Frontmatter

Toute note commence par :

```yaml
---
type: session|decision|project|area|entity|history|note|source|map|deliverable|proposal|daily|weekly|monthly
description: "Une phrase autonome : ce que contient la note."
created: AAAA-MM-JJ
updated: AAAA-MM-JJ
status: …            # valeurs selon le type, cf. _meta/templates/
---
```

Champs optionnels communs : `project: "[[slug]]"`, `aliases: []`, `tags: []`, `related: ["[[x]]"]`, `context: perso|pro`. Dates en `AAAA-MM-JJ` ; un lien dans une propriété s'écrit entre guillemets ; pas de propriété imbriquée ; les listes sont des listes YAML. Les gabarits complets sont dans `_meta/templates/<type>.md`.

### 3.3 Nommage

- **Slug** ASCII, en minuscules, avec des tirets, **unique dans tout le cerveau** (Obsidian résout un lien par nom de fichier). Le titre lisible va dans le `# Titre`. `aliases` : tous les noms employés (prénom, pseudo, faute de dictée) ; c'est ce qui permet de retrouver la fiche.
- Entités : leur nom. Notes : la thèse (`les-migrations-se-testent-sur-une-copie-de-prod`). Sources : `auteur-annee-titre` ou `outil-sujet`.
- Décisions : `AAAA-MM-JJ-<slug>`. Sessions : `AAAA-MM-JJ-HHMM-<machine>-<agent>` (`brain session new`).

### 3.4 Découpage

- **Hub de projet** : 900 mots au plus ; le dimanche, le rêve range les observations au-delà des 15 dernières dans l'historique.
- **Note** : une thèse, 150 à 500 mots. Au-delà d'environ 600 mots, découper.
- **Section `##`** : se lit seule ; titre spécifique (« JWT : durée de vie », pas « Configuration ») ; 200 à 600 mots.
- **Source** de plus d'environ 3 000 mots : dossier `sources/<slug>/` avec un index `<slug>.md` et une sous-note par chapitre.
- **Carte** (`maps/`) : à créer dès qu'un domaine dépasse 15 à 20 notes.

## 4. Projets : hubs et dossiers

Un hub `projects/<slug>.md` déclare où vit le projet :

- `cwd: ["~/code/app", "~/code/app-*"]` : globs sur le chemin absolu (après expansion de `~`), dossier par dossier (`*` ne traverse pas `/`, un segment `**` couvre plusieurs dossiers) ; le dossier et tout ce qu'il contient correspondent ;
- `remote: ["github.com/moi/app"]` : comparé à `git remote get-url origin` sans schéma ni `.git` ; il doit en être l'adresse entière, le début (`github.com/moi`) ou la fin (`moi/app`), jamais un bout de nom (`moi/app` ne prend pas `moi/app-tools`).

`brain project [chemin]` applique la règle : le glob au **préfixe littéral le plus long** gagne, sinon le `remote` le plus précis. La table « Dossier → projet » d'`index.md` est générée depuis ces champs : il n'existe aucune autre table à maintenir.

## 5. Automatique (ne pas faire à la main)

- **`brain commit`** (toutes les 15 min) : répare les clés de frontmatter en double laissées par une fusion, régénère `index.md`, commit l'historique ; en mode git : `pull --rebase` puis `push`.
- **Rêve** (chaque nuit, sur la machine `history_host`) : attend 10 minutes sans écriture, relit les conversations avec l'assistant (`sources.chat_command`), les réunions déposées dans `raw/docs/` ou `projects/<slug>/`, les sessions et les captures, avec les fiches de tous ceux dont on a parlé. Il **applique directement** : synthèses, faits, liens et captures rangées, les gens d'abord ; la technique, les décisions et les notes sont plafonnées. Il écrit `journal/AAAA/AAAA-MM-JJ.md` (weekly le dimanche, monthly en fin de mois). Le dimanche, il remet au propre les fiches de la semaine.
- **Ce qui attend ton accord** : une décision écrite par le rêve reste `proposed` 7 jours, puis devient `accepted` si personne ne l'annule ; une préférence devient une proposition dans `inbox/proposals/`, car chaque agent la lirait comme une consigne.
- **Tissage**, avec ou sans LLM : liens vers un alias → slug canonique, blocs `<!-- auto:links -->` ; ceux des personnes listent où leur nom apparaît.
- **Digest** (le matin) : actions numérotées, rangées par personne et par projet. Silence = gardé ; `brain dream undo AAAA-MM-JJ <N|all>` annule.

## 6. Règles perso

À remplir par {{owner}} : invariants propres, outils de suivi des tâches, règles de déploiement, ce qu'un agent ne doit jamais faire sans feu vert.

- (exemple) Déployer, redémarrer ou modifier une variable de production : feu vert explicite, avec le projet et la machine.
