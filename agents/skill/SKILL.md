---
name: 2brain
description: >-
  Mémoire persistante partagée par tous tes agents (cerveau 2brain, coffre Obsidian en Markdown).
  À utiliser au démarrage de session, et dès qu'on parle de quelqu'un, du propriétaire lui-même, de mémoire,
  de ce qui a été fait, d'un projet, d'une décision, d'une anecdote, d'une note ou d'un livrable à garder.
---

# 2brain

Le contrat qui fait foi est **`{{brain_dir}}/START.md`** : lis-le d'abord. Cette skill n'ajoute que des recettes.

## Lire

1. `START.md`, puis `profile/owner.md` et `profile/preferences.md`, puis `index.md`.
2. Projet actif : `brain project` (dossier courant). Ouvre `projects/<slug>.md`, « Où on en est » d'abord.
3. Une personne, un projet, une chose : `brain show <nom> [mots]` (prénom, alias ou faute de frappe) affiche la fiche et où on en parle. `brain people` liste les gens.
4. Chercher :
   - savoir curé : `rg -n '<mot>' {{brain_dir}} --glob '!raw/**'`
   - qui cite une note : `rg -l '\[\[<slug>' {{brain_dir}}`
   - preuve d'origine : `rg -n '<mot>' {{brain_dir}}/raw/sessions`

## Écrire (règles : START §2)

- Quelqu'un ou le propriétaire : tout de suite, `brain add <nom|owner> histoire|moment|savoir|fait "…"` ; une anecdote garde ses détails. Nouvelle personne : `brain new "Prénom Nom" "<qui c'est>" --alias <pseudo>`.
- Fin de session : `brain session new --agent <ton-nom> --title "…"` affiche le chemin du fichier ; remplis Fait, Décidé, La vie et les gens, Appris / pièges, Reste à faire. Ne le modifie plus ensuite.
- Fait durable : une ligne `- AAAA-MM-JJ — …` sous `## Observations` de la note concernée, puis mets à jour `updated:`.
- Décision : `decisions/AAAA-MM-JJ-<slug>.md` (gabarit `_meta/templates/decision.md`), avec un lien dans le hub du projet.
- Piège propre à l'installation et impossible à deviner : `brain add <chose> repere "…"`.
- Interdits : modifier `raw/`, `journal/` ou `index.md` ; écrire un secret.

## Vérifier

`brain check` contrôle frontmatter, nommage et liens. `brain index` régénère la carte (automatique à chaque `brain commit`).
