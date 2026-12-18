---
name: 2brain
description: >-
  Mémoire persistante partagée par tous tes agents (cerveau 2brain, coffre Obsidian en Markdown).
  À utiliser au démarrage de session, et dès qu'on parle de mémoire, de ce qui a été fait, d'un projet,
  d'une décision, d'une leçon, d'une note ou d'un livrable à garder.
---

# 2brain

Le contrat qui fait foi est **`{{brain_dir}}/START.md`** : lis-le d'abord. Cette skill n'ajoute que des recettes.

## Lire

1. `START.md`, puis `profile/owner.md` et `profile/preferences.md`, puis `index.md`.
2. Projet actif : `brain project` (dossier courant). Sinon, par un alias : `rg -i '<nom>' {{brain_dir}}/index.md`. Ouvre `projects/<slug>.md` : ses leçons sont dans « Réseau (auto) ».
3. Chercher :
   - savoir curé : `rg -n '<mot>' {{brain_dir}} --glob '!raw/**'`
   - leçons : `rg -il '<mot>' {{brain_dir}}/lessons`, puis ne garder que `status: active`
   - qui cite une note : `rg -l '\[\[<slug>' {{brain_dir}}`
   - preuve d'origine : `rg -n '<mot>' {{brain_dir}}/raw/sessions`

## Écrire (règles : START §2)

- Fin de session : `brain session new --agent <ton-nom> --title "…"` affiche le chemin du fichier ; remplis Fait, Décidé, Appris / pièges, Leçons appliquées (`[[slug]]` des leçons suivies : c'est ce qui les garde actives), Reste à faire. Ne le modifie plus ensuite.
- Fait durable : une ligne `- AAAA-MM-JJ — …` sous `## Observations` de la note concernée, puis mets à jour `updated:`.
- Décision : `decisions/AAAA-MM-JJ-<slug>.md` (gabarit `_meta/templates/decision.md`), avec un lien dans le hub du projet.
- Leçon : dans « Appris / pièges » de la session, le rêve s'en charge ; directement dans `lessons/` (en `active`) si le propriétaire l'énonce.
- Leçon propre à un dépôt : recopie sa `rule` dans le `AGENTS.md` du dépôt, puis ajoute ce fichier à `embedded_in`.
- Interdits : modifier `raw/`, `journal/` ou `index.md` ; écrire un secret.

## Vérifier

`brain check` contrôle frontmatter, nommage et liens. `brain index` régénère la carte (automatique à chaque `brain commit`).
