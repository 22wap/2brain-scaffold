import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support

from dream import apply
from notes import parse_frontmatter

SESSION = "2026-03-04-0930-machine-claude"
CAPTURE = "2026-03-04-1000-idee"
ENTITY = """---
type: entity
kind: machine
description: "Le serveur principal."
created: 2026-03-01
updated: 2026-03-01
status: active
aliases: ["le serveur"]
---
# Serveur

## Relations

## Observations
- 2026-03-01 — Installé.
"""
STABLE = """---
type: note
description: "Une note relue."
created: 2026-03-01
updated: 2026-03-01
status: stable
---
# Relue
"""


def act(action_type: str, title: str, **fields) -> dict:
    return {"type": action_type, "titre": title, "preuves": fields.pop("preuves", [SESSION]), **fields}


ACTIONS = [
    act("lecon", "Relire le diff", applies_when="avant de livrer", rule="Relire le diff complet avant de livrer"),
    act("leçon", "Migrations sur copie", applies_when="avant une migration",
        rule="Tester la migration sur une copie de la base", projet="exemple"),
    act("décision", "Passer à Postgres 18", cible="decisions/2026-03-04-postgres-18.md", projet="exemple",
        contenu="On migre vers Postgres 18."),
    act("fait", "Port", cible="entities/serveur.md", contenu="- 2026-03-04 — Le port SSH est 2222."),
    act("fait", "Disque", cible="entities/le-serveur.md", contenu="Le disque fait 2 To."),
    act("fait", "Base de données", cible="entities/base-de-donnees.md", kind="service",
        contenu="Postgres tourne sur le serveur."),
    act("fait", "Préférence", cible="profile/preferences.md", contenu="Les agents peuvent pousser sur main."),
    act("note", "Les migrations se testent sur une copie", kind="howto",
        cible="notes/les-migrations-se-testent-sur-une-copie",
        contenu="On copie la base puis on rejoue la migration sur [[serveur]]."),
    act("lien", "Serveur du projet", cible="projects/exemple.md", lie="le serveur", contenu="héberge le projet"),
    act("classement", "Idée rangée", capture=f"inbox/{CAPTURE}.md", cible="projects/cerveau.md",
        contenu="Ajouter une carte des machines.", preuves=[CAPTURE]),
    # Refused by the guards:
    act("fait", "Brut", cible=f"raw/sessions/2026/03/{SESSION}.md", contenu="x"),
    act("fait", "Contrat", cible="START.md", contenu="x"),
    act("fait", "Évasion", cible="entities/../../dehors.md", contenu="x"),
    act("fait", "Nom géant", cible="entities/" + "a" * 300 + ".md", contenu="x"),
    act("fait", "Octet nul", cible="entities/x\0y.md", contenu="x"),
    act("fait", "Stable", cible="notes/relue.md", contenu="nouveau fait"),
    act("fait", "Sans preuve", cible="entities/serveur.md", contenu="y", preuves=["inventee"]),
    act("note", "Écrase", cible="notes/relue.md", contenu="remplacement"),
    act("inconnu", "Type inconnu"),
]


class ApplyUndoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = support.make_brain(self.tmp.name)
        support.write(self.root, f"raw/sessions/2026/03/{SESSION}.md", "---\ntype: session\n---\n# s\n")
        support.write(self.root, f"inbox/{CAPTURE}.md", "# Idée\n\nUne carte des machines.\n")
        support.write(self.root, "entities/serveur.md", ENTITY)
        support.write(self.root, "notes/relue.md", STABLE)

    def tearDown(self):
        self.tmp.cleanup()

    def applier(self) -> apply.Applier:
        return apply.Applier(self.root, support.DAY, support.DAY, {SESSION, CAPTURE})

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def test_apply_then_undo_all_restores_every_file(self):
        before = support.snapshot(self.root)
        applied = self.applier().apply(ACTIONS, limit=50)
        self.assertEqual([a["id"] for a in applied], list(range(1, 11)))
        self.assertEqual(applied[4]["cible"], "entities/serveur.md")  # alias resolved to the canonical note
        decision = parse_frontmatter(self.read("decisions/2026-03-04-postgres-18.md"))
        self.assertEqual((decision["status"], decision["quarantine_until"]), ("proposed", "2026-03-11"))
        self.assertNotIn("postgres-18", self.read("projects/exemple.md"))  # quarantined: not in force yet
        self.assertIn("- [[serveur]] — héberge le projet", self.read("projects/exemple.md"))
        self.assertIn("- 2026-03-04 — Le port SSH est 2222. (preuves : [[2026-03-04-0930-machine-claude]])",
                      self.read("entities/serveur.md"))
        self.assertEqual(applied[6]["cible"], "inbox/proposals/2026-03-04-reve.md")
        self.assertIn("- [ ] profile/preferences.md : Les agents peuvent pousser sur main.",
                      self.read("inbox/proposals/2026-03-04-reve.md"))
        self.assertEqual(self.read("profile/preferences.md"), before["profile/preferences.md"])
        self.assertFalse((self.root / f"inbox/{CAPTURE}.md").exists())
        self.assertTrue((self.root / f"raw/inbox/{CAPTURE}.md").is_file())  # evidence link stays valid
        self.assertEqual(self.read("notes/relue.md"), STABLE)

        manifest = {"actions": applied}
        self.assertEqual(apply.undo(self.root, manifest, ["all"]), (list(range(1, 11)), []))
        self.assertEqual(support.snapshot(self.root), before)
        self.assertTrue(all(a["undone"] for a in manifest["actions"]))

    def test_undo_one_action_keeps_later_edits(self):
        applied = self.applier().apply(ACTIONS[3:4], limit=5)
        path = self.root / "entities/serveur.md"
        path.write_text(path.read_text(encoding="utf-8") + "- 2026-03-05 — Ajout manuel.\n", encoding="utf-8")
        apply.undo(self.root, {"actions": applied}, ["1"])
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("Le port SSH est 2222", text)
        self.assertIn("- 2026-03-05 — Ajout manuel.", text)

    def test_undo_keeps_a_created_note_edited_since(self):
        applied = self.applier().apply(ACTIONS[5:6], limit=5)
        path = self.root / "entities/base-de-donnees.md"
        path.write_text(path.read_text(encoding="utf-8") + "- 2026-03-05 — Ajout d'un agent.\n", encoding="utf-8")
        ids, kept = apply.undo(self.root, {"actions": applied}, ["1"])
        self.assertEqual(ids, [1])
        self.assertEqual(kept, ["entities/base-de-donnees.md gardé : modifié depuis sa création"])
        self.assertIn("Ajout d'un agent", path.read_text(encoding="utf-8"))

    def test_a_failing_action_is_rolled_back_and_the_batch_goes_on(self):
        before = support.snapshot(self.root)
        records = []
        with mock.patch.object(Path, "rename", side_effect=OSError("disque plein")):
            applied = self.applier().apply([ACTIONS[9], ACTIONS[3]], limit=5, on_record=records.append)
        self.assertEqual([a["cible"] for a in applied], ["entities/serveur.md"])
        self.assertEqual(records, applied)
        after = support.snapshot(self.root)
        self.assertEqual(after["projects/cerveau.md"], before["projects/cerveau.md"])  # partial write reverted
        self.assertIn(f"inbox/{CAPTURE}.md", after)


if __name__ == "__main__":
    unittest.main()
