import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import support  # noqa: F401  (engine on sys.path)

import pointers

BLOCK = "## Mémoire persistante (2brain)\nLis `~/brain/START.md`.\n"
WRAPPED = f"{pointers.START}\n## Mémoire persistante (2brain)\nLis `~/brain/START.md`.\n{pointers.END}\n"


class PointerTextTest(unittest.TestCase):
    def test_install_then_remove_gives_back_the_exact_bytes(self):
        for original in ("", "# Mes consignes\n\nRègle.\n", "sans fin de ligne", "\n\nlignes vides\n\n",
                         "# CRLF\r\nRègle.\r\n"):
            installed = pointers.install(original, BLOCK)
            self.assertEqual(pointers.install(installed, BLOCK), installed)  # idempotent
            self.assertEqual(pointers.remove(installed), original, repr(original))

    def test_block_goes_first_with_the_file_line_endings(self):
        self.assertEqual(pointers.install("# a\n", BLOCK), WRAPPED + "\n# a\n")
        self.assertEqual(pointers.install("# a\r\n", BLOCK), WRAPPED.replace("\n", "\r\n") + "\r\n# a\r\n")

    def test_block_moved_by_the_user_is_refreshed_in_place(self):
        moved = "# a\n\n" + WRAPPED.replace("START.md", "VIEUX.md") + "# b\n"
        self.assertEqual(pointers.install(moved, BLOCK), "# a\n\n" + WRAPPED + "# b\n")
        self.assertEqual(pointers.remove(moved), "# a\n\n# b\n")

    def test_incomplete_or_duplicated_markers_abort(self):
        for broken in (f"{pointers.START}\nmon texte\n", f"mon texte\n{pointers.END}\n",
                       f"{pointers.END}\n{pointers.START}\n", WRAPPED + WRAPPED):
            with self.assertRaises(pointers.MarkerError):
                pointers.install(broken, BLOCK)
            with self.assertRaises(pointers.MarkerError):
                pointers.remove(broken)

    def test_crlf_markers_are_recognized(self):
        crlf = WRAPPED.replace("\n", "\r\n") + "\r\nsuite\r\n"
        self.assertEqual(pointers.remove(crlf), "suite\r\n")


class PointerFileTest(unittest.TestCase):
    def run_cli(self, *args: str, stdin: str = "") -> int:
        with mock.patch("sys.stdin", io.StringIO(stdin)), redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()):
            return pointers.main(["pointers.py", *args])

    def test_created_file_is_removed_and_a_symlink_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = Path(tmp) / "agent" / "AGENTS.md"
            self.assertEqual(self.run_cli("install", str(created), stdin=BLOCK), 0)
            self.assertEqual(created.read_text(encoding="utf-8"), WRAPPED)
            self.assertEqual(self.run_cli("remove", str(created)), 0)
            self.assertFalse(created.exists())

            target = Path(tmp) / "dotfiles-CLAUDE.md"
            target.write_bytes(b"# moi\r\n")
            link = Path(tmp) / "CLAUDE.md"
            os.symlink(target, link)
            self.run_cli("install", str(link), stdin=BLOCK)
            self.assertTrue(link.is_symlink())
            self.run_cli("remove", str(link))
            self.assertEqual(target.read_bytes(), b"# moi\r\n")

    def test_lone_marker_leaves_the_file_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "GEMINI.md"
            path.write_text(f"{pointers.START}\nmes notes\n", encoding="utf-8")
            self.assertEqual(self.run_cli("install", str(path), stdin=BLOCK), 1)
            self.assertEqual(path.read_text(encoding="utf-8"), f"{pointers.START}\nmes notes\n")


if __name__ == "__main__":
    unittest.main()
