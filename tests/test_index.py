import tempfile
import unittest

import support

import index
from dream import weave


class IndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = support.make_brain(self.tmp.name)
        support.write(self.root, "lessons/tester-les-migrations.md",
                      support.lesson("Tester les migrations sur une copie", scope='"[[exemple]]"'))
        support.write(self.root, "lessons/relire-le-diff.md", support.lesson("Relire le diff avant de pousser"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_lessons_are_counted_not_listed(self):
        index.build(self.root, support.DAY)
        text = (self.root / "index.md").read_text(encoding="utf-8")
        section = text.split("## Leçons", 1)[1].split("\n## ", 1)[0]
        self.assertIn("2 actives (dont 0 à revoir)", section)
        self.assertNotIn("[[tester-les-migrations]]", text)
        self.assertNotIn("[[relire-le-diff]]", text)

    def test_cwd_table_is_generated_from_hubs(self):
        index.build(self.root, support.DAY)
        text = (self.root / "index.md").read_text(encoding="utf-8")
        self.assertIn("## Dossier → projet", text)
        self.assertIn("| `~/code/exemple` · `~/code/exemple-*` | `github.com/moi/exemple` | [[exemple]] |", text)

    def test_project_lessons_live_in_their_hub(self):
        weave.rewire(self.root)
        hub = (self.root / "projects/exemple.md").read_text(encoding="utf-8")
        self.assertIn("[[tester-les-migrations]] : Tester les migrations sur une copie", hub)
        self.assertNotIn("[[relire-le-diff]]", hub)


if __name__ == "__main__":
    unittest.main()
