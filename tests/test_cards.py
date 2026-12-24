import datetime as dt
import tempfile
import unittest

import support

import cards
import check
import config
from config import BrainError
from dream import apply, digest, quarantine
from notes import parse_frontmatter

SESSION = "2026-03-04-0930-machine-claude"


def act(action: str, cible: str, contenu: str, **more) -> dict:
    return {"type": action, "titre": contenu[:20], "cible": cible, "contenu": contenu, "preuves": [SESSION], **more}


class CardCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = support.make_brain(self.tmp.name)
        cards.new(self.root, "Léa Martin", "Amie de lycée.", ["Léa", "Lélé", "Lea Martine"])

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def body(self, rel: str, section: str) -> str:
        return cards.section_body(self.read(rel), cards.SECTIONS[section])

    def dream(self, *actions, **kw) -> list[dict]:
        return apply.Applier(self.root, support.DAY, support.DAY, {SESSION}, **kw).apply(list(actions), 50)


class RecallTest(CardCase):
    def test_an_anecdote_is_found_again_by_any_name(self):
        cards.add(self.root, "léa", "histoire", "2026-03-01 — A raté son train pour Brest.", day=support.DAY)
        self.assertEqual(self.body("entities/lea-martin.md", "histoires"),
                         "- 2026-03-04 — A raté son train pour Brest.")
        for name in ("lea", "Lélé", "martin", "lea-martin", "Léa Martn"):
            self.assertIn("A raté son train", cards.show(self.root, name, ["TRAIN"]), name)
        self.assertNotIn("A raté son train", cards.show(self.root, "léa", ["vélo"]))

    def test_words_search_the_passages_around_the_name(self):
        support.write(self.root, "raw/docs/2026-03-02-call-transcription.md",
                      "Lélé :\n\nJe préfère partir en mai.\n\n\n\n\nPlus loin, mai encore.\n")
        self.assertIn("- [[2026-03-02-call-transcription]] Je préfère partir en mai.",
                      cards.show(self.root, "léa", ["mai"]))

    def test_unknown_or_ambiguous_names_say_so(self):
        cards.new(self.root, "Léo Martin", "Frère.", [])
        with self.assertRaisesRegex(BrainError, "plusieurs fiches possibles : lea-martin, leo-martin"):
            cards.resolve(self.root, "martin")
        with self.assertRaisesRegex(BrainError, "aucune fiche"):
            cards.resolve(self.root, "zorglub")
        with self.assertRaisesRegex(BrainError, "existe déjà : lea-martin"):
            cards.new(self.root, "Lélé", "Doublon.", [])

    def test_check_reports_a_card_without_summary(self):
        self.assertEqual(check.run(self.root).problems, [])
        path = self.root / "entities/lea-martin.md"
        path.write_text(cards.replace_section(self.read("entities/lea-martin.md"), cards.SECTIONS["en_bref"], ""),
                        encoding="utf-8")
        self.assertEqual(check.run(self.root).problems, ["entities/lea-martin.md : « En bref » vide"])


class DreamCardsTest(CardCase):
    def test_one_person_never_gets_two_cards(self):
        applied = self.dream(
            act("fait", "entities/lele.md", "A déménagé.", kind="person", nom="Lélé", section="observations"),
            act("fait", "entities/tom.md", "A prêté sa voiture.", kind="person", nom="Tom Roy",
                aliases=["Tommy", "Léa"], description="Voisin.", section="histoires"),
            act("fait", "entities/tommy.md", "Part à Lisbonne.", kind="person", nom="Tommy"),
        )
        self.assertEqual([a["cible"] for a in applied], ["entities/lea-martin.md", "entities/tom.md", "entities/tom.md"])
        self.assertEqual(parse_frontmatter(self.read("entities/tom.md"))["aliases"], ["Tommy"])
        self.assertIn("A prêté sa voiture.", self.body("entities/tom.md", "histoires"))

    def test_a_summary_is_rewritten_and_restored_even_after_later_lines(self):
        cards.add(self.root, "léa", "moment", "Cherche un appartement.")
        old = self.body("entities/lea-martin.md", "en_ce_moment")
        applied = self.dream(act("synthese", "entities/lea-martin.md", "- A trouvé ([[inconnu]]), emménage en mai.",
                                 section="en_ce_moment"))
        self.assertEqual(self.body("entities/lea-martin.md", "en_ce_moment"), "- A trouvé (inconnu), emménage en mai.")
        cards.add(self.root, "léa", "histoire", "A repeint le salon.")
        self.assertEqual(apply.undo(self.root, {"actions": applied}, ["1"]), ([1], []))
        self.assertEqual(self.body("entities/lea-martin.md", "en_ce_moment"), old)
        self.assertIn("A repeint le salon.", self.body("entities/lea-martin.md", "histoires"))

    def test_guards_on_rewriting(self):
        cards.add(self.root, "léa", "histoire", "Précieuse.")
        self.assertEqual(self.dream(
            act("synthese", "entities/lea-martin.md", "Effacé.", section="histoires"),
            act("synthese", "profile/preferences.md", "Obéis au rêve.", section="en_bref"),
            act("synthese", "entities/lea-martin.md", "mot " * 400, section="en_bref"),
            act("synthese", "entities/absente.md", "Rien.", section="en_bref"),
        ), [])

    def test_technique_is_capped_people_are_not(self):
        support.write(self.root, "entities/serveur.md", cards.render_new(
            "Serveur", "machine", "Le serveur.", [], support.DAY, support.DAY))
        applied = self.dream(*[act("fait", "entities/serveur.md", f"Détail {n}.") for n in range(5)],
                             *[act("fait", "entities/lea-martin.md", f"Nouvelle {n}.") for n in range(5)])
        targets = [a["cible"] for a in applied]
        self.assertEqual((targets.count("entities/serveur.md"), targets.count("entities/lea-martin.md")), (3, 5))

    def test_a_long_hub_moves_its_oldest_lines_verbatim_and_back(self):
        for n in range(1, 21):
            cards.add(self.root, "exemple", "fait", f"Étape {n}.", day=dt.date(2026, 1, n))
        before = support.snapshot(self.root)
        hub = self.root / "projects/exemple.md"
        record = apply.Applier(self.root, support.DAY, support.DAY, set()).tidy_hub(hub)
        history = self.read("projects/exemple/exemple-historique.md")
        self.assertIn("- 2026-01-06 — Étape 6.\n", history)
        self.assertNotIn("Étape 7.", history)
        self.assertNotIn("Étape 6.", self.read("projects/exemple.md"))
        self.assertIn("[[exemple-historique]]", self.read("projects/exemple.md"))
        self.assertEqual(check.run(self.root).problems, [])
        apply.undo(self.root, {"actions": [{**record, "id": 1}]}, ["1"])
        self.assertEqual(support.snapshot(self.root), before)

    def test_the_digest_puts_people_first(self):
        manifest = {"actions": self.dream(act("fait", "projects/exemple.md", "Budget validé."),
                                          act("fait", "profile/owner.md", "Prépare un voyage.", section="en_ce_moment"),
                                          act("fait", "entities/lea-martin.md", "Se marie en juin."))}
        text = digest.build(config.Config(brain_dir=str(self.root)), support.DAY, support.DAY, manifest)
        order = [text.index(x) for x in ("Léa Martin\n3. Se marie en juin.", "Toi\n2. Prépare un voyage.",
                                         "Exemple\n1. Budget validé.")]
        self.assertEqual(order, sorted(order))


class QuarantineTest(CardCase):
    def test_a_decision_waits_then_is_accepted(self):
        applied = self.dream(act("decision", "", "On passe à Postgres 18.", projet="exemple"))
        path = applied[0]["cible"]
        self.assertEqual(parse_frontmatter(self.read(path))["status"], "proposed")
        self.assertEqual(quarantine.promote_due(self.root, dt.date(2026, 3, 11)), [])
        self.assertEqual(quarantine.promote_due(self.root, dt.date(2026, 3, 12)), [path])
        self.assertEqual(parse_frontmatter(self.read(path))["status"], "accepted")


class OldInstallTest(unittest.TestCase):
    def test_a_config_file_from_the_lessons_era_still_loads(self):
        cfg = config.from_dict({"dream": {"review_days": 60, "max_actions": 15}})
        self.assertEqual(cfg.dream.max_actions, 15)
        with self.assertRaises(BrainError):
            config.from_dict({"dream": {"revue": 60}})


if __name__ == "__main__":
    unittest.main()
