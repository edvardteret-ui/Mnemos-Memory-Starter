"""End-to-end test with synthetic records in a throwaway directory."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Timer


class EmptyInstall(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("starter.py", "team.template.json", "dom.py", "continuity.py"):
                shutil.copyfile(Path(__file__).with_name(name), base / name)
            env = dict(
                os.environ,
                HOME=tmp,
                USERPROFILE=tmp,
                LOCALAPPDATA=tmp,
                APPDATA=tmp,
                PYTHONIOENCODING="utf-8",
            )
            env.pop("T3CODE_THREAD_ID", None)

            def run(command, text="", fail=False):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", *command.split()],
                    env=env,
                    cwd=base,
                    input=text,
                    encoding="utf-8",
                    capture_output=True,
                    timeout=45,
                )
                if fail:
                    self.assertNotEqual(result.returncode, 0)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return result.stdout.strip()

            def counts():
                return json.loads(run("starter.py check"))

            run("starter.py init")
            self.assertEqual(counts(), dict(agents=0, projects=0, grants=0, notes=0, engrams=0))
            run("starter.py init", fail=True)
            run("starter.py register --who a --name One --thread t")
            run("starter.py register --who b --name Two --thread t", fail=True)
            run("starter.py register --who a --project P")
            for scope in (
                "personal --state verified",
                "project --project P --state verified",
                "house",
            ):
                args = f"dom.py {scope} --who a --tag test"
                private = json.loads(run(args, "Synthetic sample"))
                run(f"starter.py publish --who a --ref {private['id']} --rev 1", fail=True)
            self.assertEqual(counts()["engrams"], 0)
            note = json.loads(
                run(
                    "dom.py house --who a --tag test --state verified",
                    "Use the synthetic sandbox for integration tests.",
                )
            )
            cmd = f"starter.py publish --who a --ref {note['id']} --rev "
            run("starter.py register --who b --name Two")
            run(cmd.replace("--who a", "--who b") + "1", fail=True)
            run(cmd + "2", fail=True)
            run(cmd + "1")
            self.assertEqual(counts()["engrams"], 1)
            self.assertEqual(counts()["notes"], 4)
            spec = json.loads((base / ".memory/mcp-local.json").read_text("utf-8"))["mcpServers"][
                "team-mnemos"
            ]
            self.assertEqual(Path(spec["args"][-1]), base / ".memory/mnemos.db")
            msgs = [
                dict(
                    id=1,
                    method="initialize",
                    params=dict(
                        protocolVersion="2025-06-18",
                        capabilities={},
                        clientInfo=dict(name="test", version="1"),
                    ),
                ),
                dict(method="notifications/initialized"),
                dict(id=2, method="tools/list", params={}),
                dict(
                    id=3,
                    method="tools/call",
                    params=dict(name="mnemos_recall", arguments={"query": "synthetic sandbox"}),
                ),
            ]
            results = {}
            with subprocess.Popen(
                [spec["command"], *spec["args"]],
                env=env,
                cwd=base,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
            ) as proc:
                timeout = Timer(45, proc.kill)
                timeout.start()
                try:
                    for msg in msgs:
                        proc.stdin.write(json.dumps(dict(jsonrpc="2.0", **msg)) + "\n")
                        proc.stdin.flush()
                        if "id" in msg:
                            while True:
                                line = proc.stdout.readline()
                                if not line:
                                    self.fail(proc.stderr.read())
                                reply = json.loads(line)
                                if reply.get("id") == msg["id"]:
                                    self.assertNotIn("error", reply)
                                    results[msg["id"]] = reply["result"]
                                    break
                finally:
                    proc.stdin.close()
                    proc.wait()
                    timeout.cancel()
                self.assertEqual(proc.returncode, 0, proc.stderr.read())
            self.assertTrue(
                {"mnemos_capture", "mnemos_recall"} <= {t["name"] for t in results[2]["tools"]}
            )
            self.assertIn("synthetic sandbox", str(results[3]).lower())
            self.assertNotIn("Synthetic sample", str(results[3]))


if __name__ == "__main__":
    unittest.main()
