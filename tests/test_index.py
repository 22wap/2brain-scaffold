import tempfile
import unittest

import support

import cards
import index
from dream import weave


class IndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = support.make_brain(self.tmp.name)
        support.write(self.root, "entities/lea-martin.md", cards.render_new(
            "Léa Martin", "person", "Amie de lycée.", ["Léa", "Lélé"], support.DAY, support.DAY))

    def tearDown(self):
        self.tmp.cleanup()

    def test_people_come_first_with_the_aliases_that_help(self):
        index.build(self.root, support.DAY)
        text = (self.root / "index.md").read_text(encoding="utf-8")
        self.assertIn("- [[lea-martin]] : Amie de lycée. · alias : Lélé\n", text)
        self.assertLess(text.index("## Les gens"), text.index("## Projets et domaines"))

    def test_cwd_table_is_generated_from_hubs(self):
        index.build(self.root, support.DAY)
        text = (self.root / "index.md").read_text(encoding="utf-8")
        self.assertIn("## Dossier → projet", text)
        self.assertIn("| `~/code/exemple` · `~/code/exemple-*` | `github.com/moi/exemple` | [[exemple]] |", text)

    def test_a_person_card_lists_where_the_name_is_spoken(self):
        support.write(self.root, "raw/sessions/2026/03/2026-03-04-0930-m-claude.md", "# s\n\nVu lélé hier.\n")
        support.write(self.root, "raw/sessions/2026/03/2026-03-04-1030-m-claude.md", "# s\n\nGaléasse.\n")
        weave.rewire(self.root)
        card = (self.root / "entities/lea-martin.md").read_text(encoding="utf-8")
        self.assertIn("- **Mentions** : [[2026-03-04-0930-m-claude]]\n", card)


if __name__ == "__main__":
    unittest.main()
