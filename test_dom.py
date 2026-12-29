import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dom import Memory


class Test(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        self.m = Memory(
            p,
            p / "local",
            dict(
                agents=dict(a="One", b="Two", c="Three"),
                projects={k: dict(sections=[dict(owner=x) for x in "ab"]) for k in ("A", "B")},
            ),
        )
        self.m.init()
        self.do = self.m.run
        self.note = self.do("a", "personal", text="private-sample", tag="method", state="active")[
            "id"
        ]

    def test_two_objects(self):
        for k in "AB":
            self.do("a", "project", project=k, tag="threshold", text=k)
        for k in "AB":
            self.assertEqual([k], [r["text"] for r in self.do("a", "brief", project=k)])
            self.assertEqual([k], [r["text"] for r in self.do("b", project=k)])
        with self.assertRaises(PermissionError):
            self.do("c", project="A")
        with self.assertRaises(PermissionError):
            self.do("a", "read", project="B", ref=self.do("b", project="A")[0]["id"])

    def test_selective(self):
        self.assertEqual(self.do("b"), [])
        self.do("a", "grant", ref=self.note, target="project/A")
        self.assertEqual(self.do("b", "brief", project="A")[0]["id"], self.note)
        self.assertEqual(self.do("b", project="B"), [])
        self.do("a", "grant", ref=self.note, target="house")
        self.assertEqual(self.do("c")[0]["id"], self.note)
        self.assertNotIn(b"private-sample", self.m.path.read_bytes())

    def test_review(self):
        self.do("a", "grant", ref=self.note, target="b")
        answer = self.do(
            "b", "project", project="A", text="measurement", tag="reply", parent=self.note
        )
        with self.assertRaises(PermissionError):
            self.do("b", "revise", ref=self.note, text="new", rev=1)
        self.do("a", "revise", ref=self.note, text="new", rev=1)
        with self.assertRaises(ValueError):
            self.do("a", "revise", ref=self.note, text="stale", rev=1)
        self.assertEqual(self.do("b", "changes", project="A")[0]["status"], "source unavailable")
        self.assertEqual(self.do("b", "read", project="A", ref=answer["id"]), answer)
        self.do("a", "grant", ref=self.note, target="b")
        self.assertEqual(self.do("b", "changes", project="A")[0]["status"], "source changed")
        self.assertEqual(len(self.do("a", "history", ref=self.note)), 2)
        with self.assertRaises(PermissionError):
            self.do("b", "history", ref=self.note)

    def test_restore(self):
        self.do("a", "grant", ref=self.note, target="b")
        snapshot = self.m.path.read_bytes()
        self.do("a", "revoke", ref=self.note, target="b")
        self.do("a", "house", text="ok", tag="shared")
        self.m.path.write_bytes(snapshot)
        self.assertEqual(self.do("b"), [])
        self.do("a", "grant", ref=self.note, target="b")
        (self.m.local / "permissions.sqlite").unlink()
        self.assertEqual(self.do("b"), [])
        self.assertEqual(self.do("a")[0]["id"], self.note)


if __name__ == "__main__":
    unittest.main()
