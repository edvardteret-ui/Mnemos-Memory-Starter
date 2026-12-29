import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import continuity as c
from dom import Memory


class Continuity(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.team = dict(
            agents={"a": "One", "b": "Two"},
            projects={
                "P": dict(sections=[dict(owner="a", thread="t"), dict(owner="b", thread="u")]),
                "R": dict(sections=[dict(owner="a", thread="v")]),
            },
        )
        self.m = Memory(self.root, self.root / "local", self.team)
        self.m.init()
        self.rows = [
            (n, "r" + str(n), pr, mo, "failed" if n == 143 else "completed")
            for n, pr, mo in [
                (143, "A", "one"),
                (144, "B", "two"),
                (150, "C", "three"),
                (158, "A", "one"),
            ]
        ]

    def save(self, n=143, rev=0, branch="t", project="P"):
        return self.m.run(
            "a",
            "checkpoint",
            branch=branch,
            project=project,
            through=n,
            run_id="r" + str(n),
            text="local-private",
            rev=rev,
        )

    def test_return(self):
        view = c.overview(self.rows, self.save())
        self.assertEqual(view["switches"], 3)
        self.assertEqual(view["gaps_between"], [[144, 150], [150, 158]])
        self.assertEqual(view["interrupted"], [143])
        self.assertEqual(view["from_run"], 143)
        self.assertEqual(view["through"], 158)
        with self.assertRaises(ValueError):
            c.overview(self.rows[1:], self.save(143, 1))

    def test_same_provider_model_change(self):
        self.assertEqual(
            c.overview([(1, "x", "A", "v1", "completed"), (2, "y", "A", "v2", "running")])[
                "switches"
            ],
            1,
        )

    def test_isolation(self):
        note = self.save()
        self.assertIsNone(self.m.run("b", "anchor", branch="t", project="P"))
        self.assertIsNone(self.m.run("a", "anchor", branch="v", project="R"))
        self.assertEqual(self.m.run("a", "previous", branch="u", project="R"), [])
        self.assertNotIn("text", self.m.run("a", "previous", branch="z", project="P")[0])
        self.assertEqual(self.m.run("a", "brief", project="P"), [])
        with self.assertRaises(PermissionError):
            self.m.run("b", "read", project="P", ref=note["id"])
        with self.assertRaises(ValueError):
            self.m.run("a", "grant", project="P", ref=note["id"], target="b")
        self.assertNotIn(b"local-private", self.m.path.read_bytes())

    def test_revision_and_history(self):
        self.save()
        note = self.save(150, 1)
        for n, rev in [(158, 1), (143, 2)]:
            with self.assertRaises(ValueError):
                self.save(n, rev)
        self.assertEqual(
            [r["through"] for r in self.m.run("a", "history", ref=note["id"], project="P")],
            [143, 150],
        )

    def test_cli_guard(self):
        with (
            patch.dict(c.os.environ, {"T3CODE_THREAD_ID": "t"}),
            patch.object(c, "metadata", return_value=self.rows),
        ):
            with self.assertRaises(ValueError):
                c.checkpoint(self.m, "a", "P", None, 144, 0, "test")
            with self.assertRaises(ValueError):
                c.inspect_branch(self.m, "b", "P")
            with self.assertRaises(ValueError):
                c.inspect_branch(self.m, "a", "R", "v")
            self.assertEqual(c.checkpoint(self.m, "a", "P", None, 158, 0, "test")["rev"], 1)
            self.assertEqual(c.inspect_branch(self.m, "a", "P")[0]["from_run"], 158)

    def test_missing_and_ambiguous(self):
        with self.assertRaises(ValueError):
            c.identify(self.team, "a", "P", current="")
        self.team["projects"]["R"]["sections"][0]["thread"] = "t"
        with self.assertRaises(ValueError):
            c.bindings(self.team)

    def test_metadata(self):
        path = self.root / "test.sqlite"
        with self.assertRaises(sqlite3.Error):
            c.metadata("t", path)
        self.assertFalse(path.exists())
        db = sqlite3.connect(path)
        db.execute(
            "CREATE TABLE orchestration_v2_projection_runs(ordinal,run_id,provider_instance_id,provider,payload_json,status,thread_id)"
        )
        db.execute(
            """INSERT INTO orchestration_v2_projection_runs VALUES(1,'r',null,'A','{"modelSelection":{"model":"v1"}}','running','t')"""
        )
        db.commit()
        db.close()
        self.assertEqual(c.metadata("t", path), [(1, "r", "A", "v1", "running")])
        with self.assertRaises(ValueError):
            c.metadata("u", path)


if __name__ == "__main__":
    unittest.main()
