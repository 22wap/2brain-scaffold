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
- **Jamais de secret** : on note seulement où il se trouve (ex. `~/.config/2brain/secrets.env`).

## 1. Lire au démarrage (par paliers)

1. Ce fichier.
2. **Toujours** : `profile/owner.md` et `profile/preferences.md`.
3. `index.md` : la carte générée (projets et alias, table « Dossier → projet », entités, notes, décisions en vigueur). Absente ? Lance `brain index`.
4. **Le projet actif** : `brain project` donne le slug du dossier courant ; sinon le nom ou l'alias que cite le propriétaire (`aliases` dans `index.md`). Lis `projects/<slug>.md` : décisions en vigueur, entités, livrables et, dans « Réseau (auto) », **les leçons du projet**.
5. **À la demande** : suivre les liens `[[slug]]`, chercher (`rg -n '<mot>' --glob '!raw/**'`), remonter à `raw/` pour retrouver la preuve.

Aucun projet trouvé et aucun nommé ? On travaille avec `profile/` seul. On ne devine jamais le projet.

**Décisions** (`decisions/`) : à lire avant de proposer un choix (outil, architecture, process, convention), quand on demande « pourquoi X », ou quand deux notes se contredisent. Une décision `accepted` fait foi tant qu'aucune autre ne la remplace (`superseded_by`). On ne la rouvre pas sans fait nouveau.

**Leçons** (`lessons/`) : `index.md` n'en donne que le nombre, pour garder le démarrage léger. Celles du projet actif sont listées dans son hub. Avant une action risquée ou inhabituelle, cherche les autres : `rg -il '<mot>' lessons/`, ne garde que celles en `status: active` et applique leur `rule`.

## 2. Écrire

Tu as la **permission permanente** d'écrire sans demander quand un déclencheur se produit. On ne garde que le signal : pas d'étapes de routine, pas de sorties de commande.

| Déclencheur | Où | Comment |
|---|---|---|
| **Fin de session significative** (travail livré, décision, découverte) | `raw/sessions/AAAA/MM/AAAA-MM-JJ-HHMM-<machine>-<agent>.md` | `brain session new --agent <toi> --title "…"` crée le fichier depuis le gabarit et affiche son chemin ; remplis-le, y compris « Leçons appliquées » (les liens vers les leçons suivies). Un fichier par session, **jamais modifié ensuite** : c'est la matière première du rêve. |
| **Décision** du propriétaire | `decisions/AAAA-MM-JJ-<slug>.md` | Gabarit `decision`. `accepted` si elle est dite explicitement, sinon `proposed`. Si elle en remplace une : `supersedes` dans la nouvelle, `superseded_by` + `status: superseded` dans l'ancienne. Ajoute le lien dans le hub du projet (« Décisions en vigueur »). |
| **Fait durable** (URL, version, machine, contrainte, préférence) | La note de la chose : `entities/`, `projects/` ou `profile/` | Une ligne datée sous `## Observations` : `- AAAA-MM-JJ — le fait`. Fait périmé : le barrer (`~~…~~`) et ajouter la nouvelle ligne. Mets à jour `updated:`. |
| **Leçon** (piège, erreur évitable, règle apprise) | Section « Appris / pièges » de la session | Le rêve en fait une leçon. Directement dans `lessons/` (gabarit `lesson`) seulement si le propriétaire l'énonce. |
| **Ressource étudiée** (doc, article, spec, code) | `sources/<slug>.md` et `notes/<these>.md` | Gabarits `source` et `note`. Original immuable dans `raw/docs/`. Découpage : §3.4. |
| **Livrable** (rapport, export, analyse) | `projects/<slug>/reports/` (global : `profile/reports/`) | Frontmatter `type: deliverable`. |
| **Capture en vrac** (idée, lien à traiter) | `inbox/AAAA-MM-JJ-HHMM-<slug>.md` | Le rêve la range. |
| Jetable (brouillons, sorties intermédiaires) | Hors du cerveau | Jamais ici, jamais dans un dépôt de code. |

**Règles d'écriture**

- **Ajouter, ne pas réécrire** : on ajoute une ligne ou une section. Une note `status: stable` ne se réécrit pas : on dépose une proposition dans `inbox/proposals/` (gabarit `proposal`).
- **Ne jamais modifier** `raw/`, `journal/` (écrit par le rêve), `index.md` (généré), ni une décision `accepted` (sauf pour la passer en `superseded`).
- **Lier la première mention** de chaque projet, entité ou concept avec son slug canonique (`[[slug]]`), jamais un alias, même si la note n'existe pas encore : c'est permis, `brain check` les liste à part. Une entité importante sans note : la créer (gabarit `entity`).
- **Leçon propre à un dépôt** : quand tu travailles dans ce dépôt, recopie sa `rule` dans le `AGENTS.md` du dépôt (ou l'équivalent de ton agent), puis ajoute ce fichier à `embedded_in` dans la leçon.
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
lessons/        une leçon par fichier
projects/       hubs <slug>.md (projets et domaines de vie) ; <slug>/reports/ = livrables
entities/       une note par chose : personne, société, service, outil, machine, agent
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
type: session|decision|lesson|project|area|entity|note|source|map|deliverable|proposal|daily|weekly|monthly
description: "Une phrase autonome : ce que contient la note."
created: AAAA-MM-JJ
updated: AAAA-MM-JJ
status: …            # valeurs selon le type, cf. _meta/templates/
---
```

Champs optionnels communs : `project: "[[slug]]"`, `aliases: []`, `tags: []`, `related: ["[[x]]"]`, `context: perso|pro`. Dates en `AAAA-MM-JJ` ; un lien dans une propriété s'écrit entre guillemets ; pas de propriété imbriquée ; les listes sont des listes YAML. Les gabarits complets sont dans `_meta/templates/<type>.md`.

### 3.3 Nommage

- **Slug** ASCII, en minuscules, avec des tirets, **unique dans tout le cerveau** (Obsidian résout un lien par nom de fichier). Le titre lisible va dans le `# Titre` et dans `aliases`.
- Entités : leur nom. Notes : la thèse (`les-migrations-se-testent-sur-une-copie-de-prod`). Sources : `auteur-annee-titre` ou `outil-sujet`.
- Décisions : `AAAA-MM-JJ-<slug>`. Sessions : `AAAA-MM-JJ-HHMM-<machine>-<agent>` (`brain session new`).

### 3.4 Découpage

- **Note** : une thèse, 150 à 500 mots. Au-delà d'environ 600 mots, découper.
- **Section `##`** : se lit seule ; titre spécifique (« JWT : durée de vie », pas « Configuration ») ; 200 à 600 mots.
- **Source** de plus d'environ 3 000 mots : dossier `sources/<slug>/` avec un index `<slug>.md` et une sous-note par chapitre.
- **Carte** (`maps/`) : à créer dès qu'un domaine dépasse 15 à 20 notes.

## 4. Projets : hubs et dossiers

Un hub `projects/<slug>.md` déclare où vit le projet :

- `cwd: ["~/code/app", "~/code/app-*"]` : globs sur le chemin absolu (après expansion de `~`), dossier par dossier (`*` ne traverse pas `/`, un segment `**` couvre plusieurs dossiers) ; le dossier et tout ce qu'il contient correspondent ;
- `remote: ["github.com/moi/app"]` : comparé à `git remote get-url origin` sans schéma ni `.git` ; il doit en être l'adresse entière, le début (`github.com/moi`) ou la fin (`moi/app`), jamais un bout de nom (`moi/app` ne prend pas `moi/app-tools`).

`brain project [chemin]` applique la règle : le glob au **préfixe littéral le plus long** gagne, sinon le `remote` le plus précis. La table « Dossier → projet » d'`index.md` est générée depuis ces champs : il n'existe aucune autre table à maintenir.

## 5. Leçons : cycle de vie

- Statuts : `active` (énoncée par le propriétaire) ou `proposed` → `active` → `retired` (ou `superseded`).
- **Quarantaine** : toute leçon et toute décision écrites par le rêve arrivent en `proposed` avec `quarantine_until` (+7 jours) ; le lendemain de cette date, la leçon devient `active` et la décision `accepted`, sauf annulation : le silence vaut accord. Le digest du matin les liste. Un fait sur le propriétaire n'entre jamais directement dans `profile/` : le rêve en fait une proposition (`inbox/proposals/`).
- **Relecture** à `review_by` (+60 jours) : une leçon citée depuis `last_validated` (lien dans une session, « Leçons appliquées », ou dans le journal) ou recopiée quelque part (`embedded_in`) est prolongée de 60 jours ; sinon elle est retirée, 5 au plus par nuit. Chaque prolongation ou retrait est une action numérotée du digest, annulable par son numéro (`all` ne les annule pas).
- Pas de doublon : une leçon dont la `rule` partage au moins 80 % de ses mots avec une leçon existante n'est pas recréée ; si celle-ci était retirée, elle est réactivée (en quarantaine).
- `embedded_in` : la liste des endroits où la règle est recopiée (`AGENTS.md` d'un dépôt, skill, checklist) ; cf. §2.

## 6. Automatique (ne pas faire à la main)

- **`brain commit`** (toutes les 15 min) : répare les clés de frontmatter en double laissées par une fusion, régénère `index.md`, commit l'historique ; en mode git : `pull --rebase` puis `push` ; `git gc --auto`.
- **Rêve** (chaque nuit, sur la machine `history_host`) : attend 10 minutes sans écriture. Avec un LLM, il relit la journée (sessions, captures, décisions, diff), écrit `journal/AAAA/AAAA-MM-JJ.md` (weekly le dimanche, monthly en fin de mois) et **applique directement** faits, notes, liens et classements, chacun avec ses preuves (une capture rangée est archivée dans `raw/inbox/`) ; leçons et décisions passent par la quarantaine (§5). Puis, avec ou sans LLM : sorties de quarantaine, relecture des leçons, tissage du graphe (liens vers un alias → slug canonique, y compris dans `decisions/` ; blocs `<!-- auto:links -->` des hubs, entités, notes et cartes), index et contrôles. Ses actions ne visent jamais `raw/` (hors archive des captures), `profile/`, `_meta/`, `journal/`, `START.md`, `index.md` ni une note `stable`, et n'écrasent jamais un fichier.
- **Digest** (le matin, après le rêve) : actions numérotées, relectures, notes en quarantaine, nouveaux problèmes de `brain check`. Silence = gardé ; `brain dream undo AAAA-MM-JJ <N|all>` annule.

## 7. Règles perso

À remplir par {{owner}} : invariants propres, outils de suivi des tâches, règles de déploiement, ce qu'un agent ne doit jamais faire sans feu vert.

- (exemple) Déployer, redémarrer ou modifier une variable de production : feu vert explicite, avec le projet et la machine.
