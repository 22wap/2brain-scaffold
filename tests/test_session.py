import datetime as dt
import tempfile
import unittest
from unittest import mock

import support

import check
import session
import vault
from notes import parse_frontmatter

NOW = dt.datetime(2026, 3, 4, 9, 5)


class SessionNewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = support.make_brain(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def new(self, **kw):
        kw = {"now": NOW, "host": "Laptop", "cwd": "/hors/projet", **kw}
        return session.new_session(self.root, kw.pop("agent", "Claude"), **kw)

    def test_path_follows_the_naming_rule(self):
        first, second = self.new(title="Refonte"), self.new()
        self.assertEqual(vault.rel(self.root, first), "raw/sessions/2026/03/2026-03-04-0905-laptop-claude.md")
        self.assertEqual(vault.rel(self.root, second), "raw/sessions/2026/03/2026-03-04-0905-laptop-claude-2.md")
        self.assertTrue(session.valid_path(vault.rel(self.root, first)))
        self.assertTrue(session.valid_path(vault.rel(self.root, second)))
        text = first.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        self.assertEqual((fm["type"], fm["agent"], fm["host"], fm["created"], fm["project"]),
                         ("session", "claude", "laptop", "2026-03-04", ""))
        self.assertIn("# 2026-03-04 09:05 — Refonte", text)

    def test_a_name_taken_during_creation_moves_to_the_next_one(self):
        real = session.session_path
        raced = []

        def racing(*args):
            path = real(*args)
            if not raced:  # another agent creates the same file between the check and the open
                raced.append(path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("autre agent", encoding="utf-8")
            return path

        with mock.patch.object(session, "session_path", racing):
            created = self.new()
        self.assertEqual(created.name, "2026-03-04-0905-laptop-claude-2.md")
        self.assertEqual(raced[0].read_text(encoding="utf-8"), "autre agent")

    def test_project_comes_from_cwd_or_flag(self):
        auto = parse_frontmatter(self.new(agent="codex", cwd=str(self.root)).read_text(encoding="utf-8"))
        self.assertEqual((auto["project"], auto["cwd"]), ("[[cerveau]]", str(self.root)))
        explicit = parse_frontmatter(self.new(agent="codex", project="exemple").read_text(encoding="utf-8"))
        self.assertEqual(explicit["project"], "[[exemple]]")

    def test_bad_names_are_reported_by_check(self):
        for rel in ("raw/sessions/2026/03/2026-03-04-0905-claude.md",
                    "raw/sessions/2026/04/2026-03-04-0905-laptop-claude.md",
                    "raw/sessions/2026/03/2026-13-04-0905-laptop-claude.md",
                    "raw/sessions/2026/03/session-du-jour.md"):
            self.assertFalse(session.valid_path(rel), rel)
        support.write(self.root, "raw/sessions/2026/03/session-du-jour.md",
                      '---\ntype: session\ndescription: "x"\ncreated: 2026-03-04\n---\n')
        self.assertTrue(any("session-du-jour.md : nom de session invalide" in p
                            for p in check.run(self.root).problems))


if __name__ == "__main__":
    unittest.main()
