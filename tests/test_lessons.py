import datetime as dt
import tempfile
import unittest

import support

from dream import apply, lessons
from notes import parse_frontmatter

SESSION = "2026-03-04-0930-machine-claude"


def lecon(title: str, rule: str, projet: str = "") -> dict:
    return {"type": "lecon", "titre": title, "applies_when": "situation de test", "rule": rule,
            "projet": projet, "contenu": "contexte", "preuves": [SESSION]}


class BrainCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = support.make_brain(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def fm(self, rel: str) -> dict:
        return parse_frontmatter((self.root / rel).read_text(encoding="utf-8"))

    def applier(self, today: dt.date = support.DAY) -> apply.Applier:
        return apply.Applier(self.root, support.DAY, today, {SESSION})


class DedupTest(BrainCase):
    def test_jaccard_on_normalized_words(self):
        a = lessons.tokens("Toujours lancer les tests avant de pousser une branche")
        b = lessons.tokens("toujours lancer les TESTS avant de pousser la branche !")
        self.assertAlmostEqual(lessons.jaccard(a, b), 0.8)
        self.assertEqual(lessons.tokens("Évite l'écrasement"), lessons.tokens("evite l ecrasement"))

    def test_near_duplicate_rule_is_not_recreated(self):
        support.write(self.root, "lessons/tests-avant-push.md",
                      support.lesson("Toujours lancer les tests avant de pousser une branche"))
        applied = self.applier().apply([
            lecon("Tests avant push", "toujours lancer les tests avant de pousser la branche"),
            lecon("Sauvegarder la base", "Sauvegarder la base de données avant chaque migration"),
            lecon("Sauvegarde bis", "Sauvegarder la base de donnees avant chaque migration !"),
        ], limit=15)
        self.assertEqual([a["cible"] for a in applied], ["lessons/sauvegarder-la-base.md"])

    def test_retired_duplicate_is_revived_in_quarantine_and_undoable(self):
        before = support.write(self.root, "lessons/relire.md",
                               support.lesson("Relire le diff avant de livrer", status="retired")).read_text()
        applied = self.applier(dt.date(2026, 3, 5)).apply(
            [lecon("Relire", "relire le diff avant de livrer")], limit=5)
        self.assertEqual([a["cible"] for a in applied], ["lessons/relire.md"])
        revived = self.fm("lessons/relire.md")
        self.assertEqual((revived["status"], revived["quarantine_until"], revived["review_by"],
                          revived["last_validated"]), ("proposed", "2026-03-12", "2026-05-04", "2026-03-05"))
        self.assertIn(f"réactivée par le rêve (preuves : [[{SESSION}]])", (self.root / "lessons/relire.md").read_text())
        apply.undo(self.root, {"actions": applied}, ["all"])
        self.assertEqual((self.root / "lessons/relire.md").read_text(), before)

    def test_slug_taken_by_a_different_lesson_gets_a_suffix(self):
        support.write(self.root, "lessons/migrations.md", support.lesson("Utiliser l'outil X pour migrer"))
        applied = self.applier().apply([lecon("Migrations", "Tester chaque migration sur une copie")], limit=5)
        self.assertEqual([a["cible"] for a in applied], ["lessons/migrations-2.md"])


class QuarantineTest(BrainCase):
    def test_dream_lessons_and_decisions_wait_then_get_promoted(self):
        applied = self.applier(support.DAY + dt.timedelta(days=1)).apply([
            lecon("Relire avant de livrer", "Relire le diff complet avant de livrer"),
            lecon("Migrations sur copie", "Tester chaque migration sur une copie de la base", projet="exemple"),
            {"type": "decision", "titre": "Postgres 18", "projet": "exemple", "contenu": "On passe à Postgres 18.",
             "preuves": [SESSION]},
        ], limit=15)
        glob, scoped, decision = (self.fm(a["cible"]) for a in applied)
        self.assertEqual((glob["status"], glob["scope"], glob["quarantine_until"], glob["review_by"]),
                         ("proposed", "global", "2026-03-12", "2026-05-04"))
        self.assertEqual((scoped["status"], scoped["scope"], scoped["quarantine_until"]),
                         ("proposed", "[[exemple]]", "2026-03-12"))
        self.assertEqual((decision["status"], decision["quarantine_until"]), ("proposed", "2026-03-12"))

        self.assertEqual(lessons.promote_due(self.root, dt.date(2026, 3, 12)), [])
        self.assertEqual(len(lessons.quarantined(self.root, "lessons") + lessons.quarantined(self.root, "decisions")),
                         3)
        promoted = lessons.promote_due(self.root, dt.date(2026, 3, 13))
        self.assertEqual(sorted(promoted), sorted(a["cible"] for a in applied))
        self.assertEqual([self.fm(a["cible"])["status"] for a in applied], ["active", "active", "accepted"])
        self.assertEqual(lessons.quarantined(self.root, "lessons"), [])


class ReviewCycleTest(BrainCase):
    TODAY = dt.date(2026, 6, 1)

    def setUp(self):
        super().setUp()
        past = "2026-05-30"
        support.write(self.root, "lessons/citee.md", support.lesson("Règle citée", review_by=past))
        support.write(self.root, "lessons/integree.md",
                      support.lesson("Règle intégrée", review_by=past, embedded_in='["~/code/x/AGENTS.md"]'))
        support.write(self.root, "lessons/citee-avant.md", support.lesson("Règle citée trop tôt", review_by=past,
                                                                       last_validated="2026-04-01"))
        for n in range(6):
            support.write(self.root, f"lessons/vieille-{n}.md", support.lesson(f"Règle vieille {n}", review_by=past))
        support.write(self.root, "lessons/pas-encore.md", support.lesson("Règle récente", review_by="2026-07-01"))
        support.write(self.root, "raw/sessions/2026/05/2026-05-10-0900-machine-claude.md",
                      "---\ntype: session\n---\n# s\n\n## Leçons appliquées\n- [[citee]]\n")
        support.write(self.root, "raw/sessions/2026/03/2026-03-15-0900-machine-claude.md",
                      "---\ntype: session\n---\n# s\n\n## Leçons appliquées\n- [[citee-avant]]\n")

    def test_cited_or_embedded_extended_others_retired_five_per_night(self):
        records = lessons.review_cycle(self.root, self.TODAY, 60, start_id=4)
        verdicts = {a["cible"]: a["review"] for a in records}
        self.assertEqual(verdicts["lessons/citee.md"], "extend")
        self.assertEqual(verdicts["lessons/integree.md"], "extend")
        self.assertNotIn("lessons/pas-encore.md", verdicts)
        self.assertEqual(sum(v == "retire" for v in verdicts.values()), 5)
        self.assertEqual([a["id"] for a in records], list(range(4, 4 + len(records))))
        citee = self.fm("lessons/citee.md")
        self.assertEqual((citee["status"], citee["review_by"], citee["last_validated"]),
                         ("active", "2026-07-31", "2026-06-01"))
        self.assertEqual(len(lessons.by_state(self.root, self.TODAY, "review")), 2)  # beyond tonight's cap
        self.assertEqual(lessons.review_cycle(self.root, self.TODAY, 60, start_id=20, retired_before=5), [])

        manifest = {"actions": records}
        self.assertEqual(apply.undo(self.root, manifest, ["all"]), ([], []))  # `all` spares the review cycle
        retired = next(a for a in records if a["review"] == "retire")
        self.assertEqual(apply.undo(self.root, manifest, [str(retired["id"])])[0], [retired["id"]])
        self.assertEqual(self.fm(retired["cible"])["status"], "active")


if __name__ == "__main__":
    unittest.main()
