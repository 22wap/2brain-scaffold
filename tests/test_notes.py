import tempfile
import unittest

import support

import notes
import vault


class FactTest(unittest.TestCase):
    def test_leading_dates_are_stripped(self):
        for raw in (
            "- 2026-03-04 — Le serveur tourne en v2",
            "2026-03-04 – Le serveur tourne en v2",
            "2026-03-04 - Le serveur tourne en v2",
            "-2026-03-04—Le serveur tourne en v2",
            "- 2026-03-04 — 2026-03-04 — Le serveur tourne en v2",
            "Le serveur tourne en v2",
        ):
            self.assertEqual(notes.clean_fact(raw), "Le serveur tourne en v2", raw)

    def test_dates_inside_the_fact_are_kept(self):
        self.assertEqual(notes.clean_fact("Migration prévue le 2026-04-01"), "Migration prévue le 2026-04-01")

    def test_dated_identifiers_are_not_dates(self):
        for fact in ("2026-12-17-1936-host-agent a planté", "2026-03-04-postgres-18 est en place"):
            self.assertEqual(notes.clean_fact(fact), fact)
        self.assertEqual(notes.clean_fact("- 2026-03-04 — 2026-03-04-postgres-18 est en place"),
                         "2026-03-04-postgres-18 est en place")

    def test_fact_line_carries_one_date(self):
        line = notes.fact_line(support.DAY, "- 2026-03-03 — Le port est 8080", ["s1"])
        self.assertEqual(line, "- 2026-03-04 — Le port est 8080 (preuves : [[s1]])")


MERGED = """---
type: project
description: "Hub"
updated: 2026-03-02
status: active
aliases:
  - un
updated: 2026-03-05
status: paused
aliases:
  - deux
updated: 2026-03-03
---
# Hub

updated: 2020-01-01 reste dans le corps
"""

REPAIRED = """---
type: project
description: "Hub"
updated: 2026-03-05
status: paused
aliases:
  - deux
---
# Hub

updated: 2020-01-01 reste dans le corps
"""


class DuplicateKeysTest(unittest.TestCase):
    def test_set_field_wins_over_a_duplicate(self):
        text = notes.set_field("---\nstatus: proposed\nstatus: proposed\n---\n", "status", "active")
        self.assertEqual(notes.parse_frontmatter(text)["status"], "active")

    def test_union_duplicates_keep_max_updated_and_last_value(self):
        self.assertEqual(notes.duplicate_keys(MERGED), ["updated", "status", "aliases"])
        self.assertEqual(notes.repair_duplicate_keys(MERGED), REPAIRED)
        self.assertEqual(notes.repair_duplicate_keys(REPAIRED), REPAIRED)

    def test_vault_repair_covers_union_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = support.make_brain(tmp)
            support.write(root, "entities/serveur.md", MERGED)
            self.assertEqual(vault.repair_frontmatter(root), ["entities/serveur.md"])
            self.assertEqual((root / "entities/serveur.md").read_text(encoding="utf-8"), REPAIRED)


if __name__ == "__main__":
    unittest.main()
