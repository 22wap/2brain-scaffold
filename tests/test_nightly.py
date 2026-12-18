import datetime as dt
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

import support

import config
from config import BrainError
from dream import apply, gather, nightly
from history import History

SUNDAY = dt.date(2026, 3, 1)  # weekly summary night
SESSION = "2026-03-01-1000-machine-claude"
BEFORE_WINDOW = dt.datetime(2026, 2, 28, 12, 0)
IN_WINDOW = dt.datetime(2026, 3, 1, 10, 0)


def decision(auto: bool) -> str:
    return (f'---\ntype: decision\ndescription: "{"rêve" if auto else "agent"}"\ncreated: 2026-03-01\n'
            f'updated: 2026-03-01\nstatus: accepted\n{"auto_applied: true" if auto else ""}\n---\n# d\n')


class NightTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = support.isolated_env(self.tmp.name)
        self.env.start()
        self.root = support.make_brain(self.tmp.name)
        support.write(self.root, "entities/serveur.md",
                      "---\ntype: entity\ndescription: \"x\"\ncreated: 2026-02-01\nupdated: 2026-02-01\n---\n"
                      "# Serveur\n\n## Observations\n- 2026-02-01 — Installé.\n")
        self.cfg = config.Config(brain_dir=str(self.root), owner="Test")
        self.cfg.llm.base_url, self.cfg.llm.model = "http://127.0.0.1:9/v1", "faux"
        self.hist = History(self.cfg)
        self.hist.ensure()
        with support.git_dates(BEFORE_WINDOW):
            self.hist.commit_all("base")
        support.write(self.root, f"raw/sessions/2026/03/{SESSION}.md", "---\ntype: session\n---\n# s\n")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    @staticmethod
    def fake_llm(cfg, prompt, max_tokens=None):
        if "synthèse" in prompt.splitlines()[1]:
            raise BrainError("LLM : HTTP 400")
        actions = [
            {"type": "lecon", "titre": "Relire", "applies_when": "avant de livrer", "rule": "Relire le diff",
             "preuves": [SESSION]},
            {"type": "fait", "titre": "Port", "cible": "entities/serveur.md", "contenu": "Le port est 2222.",
             "preuves": [SESSION]},
        ]
        return {"description": "Journée test", "actions": actions}, {"prompt_tokens": 1, "completion_tokens": 1}

    def test_failed_summary_keeps_the_night_announced_and_undoable(self):
        with mock.patch.object(nightly.llm, "chat_json", self.fake_llm), redirect_stdout(io.StringIO()) as out:
            nightly.run(self.cfg, SUNDAY, wait=False)
        manifest = apply.load_manifest(self.root, SUNDAY)
        self.assertEqual([a["cible"] for a in manifest["actions"]], ["lessons/relire.md", "entities/serveur.md"])
        self.assertEqual(manifest["rollups"], [])
        self.assertTrue(manifest["finished"])
        self.assertIn("synthèse du rêve en échec", out.getvalue())
        self.assertEqual(apply.undo(self.root, manifest, ["all"])[0], [1, 2])

    def test_a_crash_after_the_actions_still_leaves_them_recorded(self):
        with mock.patch.object(nightly.llm, "chat_json", self.fake_llm), \
                mock.patch.object(nightly.weave, "rewire", side_effect=RuntimeError("panne")), \
                redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
            nightly.run(self.cfg, SUNDAY, wait=False)
        manifest = apply.load_manifest(self.root, SUNDAY)
        self.assertEqual(len(manifest["actions"]), 2)
        self.assertFalse(manifest["finished"])

    def test_material_leaves_out_the_dreams_own_writing(self):
        support.write(self.root, "decisions/2026-03-01-agent.md", decision(auto=False))
        support.write(self.root, "decisions/2026-03-01-reve.md", decision(auto=True))
        support.write(self.root, "lessons/une-lecon.md", support.lesson("Une règle du rêve"))
        serveur = self.root / "entities/serveur.md"
        serveur.write_text(serveur.read_text().replace("updated: 2026-02-01", "updated: 2026-03-01")
                           + "\n## Réseau (auto)\n<!-- auto:links -->\n- **Liens entrants** : [[cerveau]]\n"
                             "<!-- /auto:links -->\n", encoding="utf-8")
        hub = self.root / "projects/cerveau.md"
        hub.write_text(hub.read_text() + "- 2026-03-01 — Observation écrite par un agent.\n", encoding="utf-8")
        with support.git_dates(IN_WINDOW):
            self.hist.commit_all("journée")
        material = gather.gather(self.cfg, self.hist, SUNDAY)
        self.assertEqual(material["ids"], {SESSION, "2026-03-01-agent"})
        self.assertIn("Observation écrite par un agent", material["diff"])
        for noise in ("une-lecon", "2026-03-01-reve", "auto:links", "entities/serveur.md"):
            self.assertNotIn(noise, material["diff"] + material["diff_stat"])


if __name__ == "__main__":
    unittest.main()
