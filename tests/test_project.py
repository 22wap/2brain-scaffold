import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support

import project

RULES = [
    project.Rule("code", ["/w/code/*"], []),
    project.Rule("app", ["/w/code/app"], []),
    project.Rule("app-variantes", ["/w/code/app-*"], []),
    project.Rule("outil", [], ["github.com/moi/outil"]),
]


def resolve(path: str, remote: str = "", rules=RULES):
    return project.resolve(Path("/brain"), path, rules, remote_of=lambda _: remote)


class CwdTest(unittest.TestCase):
    def test_longest_literal_prefix_wins(self):
        self.assertEqual(resolve("/w/code/app"), "app")
        self.assertEqual(resolve("/w/code/app/src/lib"), "app")
        self.assertEqual(resolve("/w/code/app-api/src"), "app-variantes")
        self.assertEqual(resolve("/w/code/autre"), "code")
        self.assertIsNone(resolve("/w/documents"))

    def test_tilde_is_expanded(self):
        with mock.patch.dict(os.environ, {"HOME": "/home/u"}):
            self.assertEqual(resolve("/home/u/x/y", rules=[project.Rule("x", ["~/x"], [])]), "x")

    def test_cwd_beats_remote(self):
        self.assertEqual(resolve("/w/code/app", "git@github.com:moi/outil.git"), "app")

    def test_globs_work_per_path_segment(self):
        api = [project.Rule("api", ["/w/code/*-api"], []), project.Rule("deep", ["/w/**/docs"], [])]
        self.assertEqual(resolve("/w/code/paie-api/src", rules=api), "api")
        self.assertIsNone(resolve("/w/code/misc/old-api/src", rules=api))
        self.assertEqual(resolve("/w/a/b/docs/x", rules=api), "deep")
        self.assertEqual(resolve("/w/docs", rules=api), "deep")


class RemoteTest(unittest.TestCase):
    def test_remote_matches_normalized_origin(self):
        self.assertEqual(resolve("/tmp/clone", "git@github.com:Moi/Outil.git"), "outil")
        self.assertEqual(resolve("/tmp/clone", "https://github.com/moi/outil/"), "outil")
        self.assertEqual(resolve("/tmp/clone", "ssh://git@github.com:22/moi/outil.git"), "outil")
        self.assertIsNone(resolve("/tmp/clone", "git@github.com:moi/autre.git"))
        self.assertIsNone(resolve("/tmp/clone"))

    def test_remote_matches_whole_parts_only_longest_wins(self):
        rules = [project.Rule("app", [], ["moi/app"]), project.Rule("org", [], ["github.com/moi"]),
                 project.Rule("exact", [], ["github.com/moi/app-tools"])]
        self.assertEqual(resolve("/tmp/c", "git@github.com:moi/app.git", rules=rules), "app")
        self.assertEqual(resolve("/tmp/c", "git@github.com:moi/app-tools.git", rules=rules), "exact")
        self.assertEqual(resolve("/tmp/c", "git@github.com:moi/application.git", rules=rules), "org")
        self.assertIsNone(resolve("/tmp/c", "git@gitlab.com:moi/application.git", rules=rules))

    def test_hub_frontmatter_and_real_git_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = support.make_brain(tmp)
            clone = Path(tmp) / "ailleurs"
            subprocess.run(["git", "init", "-q", str(clone)], check=True)
            subprocess.run(["git", "-C", str(clone), "remote", "add", "origin",
                            "git@github.com:Moi/Exemple.git"], check=True)
            self.assertEqual(project.resolve(root, clone), "exemple")
            self.assertEqual(project.resolve(root, root / "notes"), "cerveau")


if __name__ == "__main__":
    unittest.main()
