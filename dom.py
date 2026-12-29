"""Scoped memory for trusted local agents. Use a stable identity across model changes."""

import argparse
import json
import os
import sqlite3
import sys
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent
BASE = ROOT / ".memory"


def private_dir(base):
    instance = (base / "instance.txt").read_text("ascii").strip()
    if uuid.UUID(hex=instance).hex != instance:
        raise ValueError("Invalid instance ID")
    return (
        Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share")
        / "MnemosStarter"
        / instance
    )


def load_team():
    return json.loads((BASE / "team.json").read_text(encoding="utf-8"))


def stamp():
    return datetime.now().astimezone().isoformat(timespec="microseconds")


def replace(path, data):
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with tmp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


class Memory:
    def __init__(self, base=BASE, local=None, team=None):
        self.local = local or private_dir(base)
        self.path = base / "history.fernet"
        self.key = self.local / "recovery.key"
        self.team = team or load_team()

    def init(self):
        if self.path.exists() or self.key.exists():
            raise FileExistsError("Memory already exists. Check both the archive and its key.")
        self.local.mkdir(parents=True, exist_ok=True)
        with self.key.open("xb") as out:
            out.write(Fernet.generate_key())
        replace(self.path, Fernet(self.key.read_bytes()).encrypt(b"{}"))

    def run(
        self,
        user,
        action="list",
        *,
        project=None,
        text="",
        tag="",
        ref="",
        target="",
        state="draft",
        query="",
        parent="",
        rev=None,
        branch="",
        through=None,
        run_id="",
    ):
        people = self.team["agents"]
        projects = self.team["projects"]
        if user not in people:
            raise ValueError("Unknown agent ID")

        def member(p, u):
            return p in projects and any(x["owner"] == u for x in projects[p]["sections"])

        if project is not None and (not project or not member(project, user)):
            raise PermissionError("No assignment for this project")
        if state not in (
            "draft",
            "verified",
            "error",
            "constraint",
            "decision",
            "active",
            "done",
            "question",
        ):
            raise ValueError("Unknown state")
        cipher = Fernet(self.key.read_bytes())
        # Restoring history without the permissions database grants no access to shared personal notes.
        with closing(sqlite3.connect(self.local / "permissions.sqlite", timeout=12)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS grants (id TEXT, version TEXT, recipient TEXT, PRIMARY KEY(id, recipient))"
            )
            db.execute("BEGIN IMMEDIATE")
            records = json.loads(cipher.decrypt(self.path.read_bytes()))

            def allowed(row):
                p = row["project"]
                if p and project != p:
                    return False
                if row["scope"] == "project":
                    return bool(project)
                if row["scope"] == "house" or row["author"] == user:
                    return True
                recipients = [user, "house"]
                if project:
                    recipients.append("project/" + project)
                return any(
                    db.execute(
                        "SELECT 1 FROM grants WHERE id=? AND version=? AND recipient=?",
                        (row["id"], row["version"], r),
                    ).fetchone()
                    for r in recipients
                )

            def require(key):
                if key not in records or not allowed(records[key][-1]):
                    raise PermissionError("Record unavailable")
                return records[key][-1]

            def display(row):
                result = {k: v for k, v in row.items() if k != "version"}
                result["name"] = people.get(row["author"], row["author"])
                return result

            if action == "changes":
                result = []
                for versions in records.values():
                    row = versions[-1]
                    if not row["parent"] or row["author"] != user or row["project"] != project:
                        continue
                    source = records[row["parent"]][-1]
                    if not allowed(source) or source["rev"] != row["source_rev"]:
                        result.append(
                            dict(
                                id=row["id"],
                                tag=row["tag"],
                                source_rev=row["source_rev"],
                                status="source changed"
                                if allowed(source)
                                else "source unavailable",
                            )
                        )
                return result
            if action in ("list", "brief"):
                rows = [
                    versions[-1]
                    for versions in records.values()
                    if "branch" not in versions[-1] and allowed(versions[-1])
                ]
                if action == "brief":
                    rows = [
                        r
                        for r in rows
                        if r["project"] == project
                        or r["scope"] == "house"
                        or (
                            project
                            and db.execute(
                                "SELECT 1 FROM grants WHERE id=? AND version=? AND recipient=?",
                                (r["id"], r["version"], "project/" + project),
                            ).fetchone()
                        )
                    ]
                rows = sorted(rows, key=lambda r: r["time"], reverse=True)
                if action == "brief" and project:
                    rows.sort(key=lambda r: r["project"] != project)
                result = [
                    display(r)
                    for r in rows
                    if query.casefold() in (r["tag"] + " " + r["text"]).casefold()
                ]
                return result[:8] if action == "brief" else result
            if action in ("read", "history", "grant", "revoke", "revise"):
                old = require(ref)
                if action == "read":
                    return display(old)
                if old["author"] != user:
                    raise PermissionError("Only the author may edit or view history")
                if action == "history":
                    return [display(r) for r in records[ref]]
                if old.get("branch"):
                    raise ValueError("Use checkpoint to update a private resume point")
                if action in ("grant", "revoke"):
                    if old["scope"] != "personal" or old["project"]:
                        raise ValueError(
                            "Only a standalone personal note outside a project can be shared"
                        )
                    if (
                        target not in people
                        and target != "house"
                        and not (target.startswith("project/") and member(target[8:], user))
                    ):
                        raise ValueError("Invalid recipient or unrelated project")
                    if action == "grant":
                        db.execute(
                            "INSERT OR REPLACE INTO grants VALUES(?,?,?)",
                            (ref, old["version"], target),
                        )
                    else:
                        db.execute("DELETE FROM grants WHERE id=? AND recipient=?", (ref, target))
                    return {"id": ref, "action": action, "target": target}
                if rev != old["rev"]:
                    raise ValueError("Read the latest revision first")
                scope, tag, parent = old["scope"], tag or old["tag"], old["parent"]
                project = old["project"]
                db.execute("DELETE FROM grants WHERE id=?", (ref,))
            elif action == "previous":
                previous = [
                    v[-1]
                    for v in records.values()
                    if v[-1].get("branch")
                    and v[-1]["branch"] != branch
                    and v[-1]["author"] == user
                    and v[-1]["project"] == project
                    and v[-1]["scope"] == "personal"
                ]
                return [
                    dict(branch=r["branch"], through=r["through"], time=r["time"])
                    for r in sorted(previous, key=lambda r: r["time"], reverse=True)[:5]
                ]
            elif action in ("anchor", "checkpoint"):
                if not branch:
                    raise ValueError("Thread required")
                old = next(
                    (
                        v[-1]
                        for v in records.values()
                        if v[-1].get("branch") == branch
                        and v[-1]["author"] == user
                        and v[-1]["project"] == project
                        and v[-1]["scope"] == "personal"
                    ),
                    None,
                )
                if action == "anchor":
                    return display(old) if old else None
                if (
                    rev != (old["rev"] if old else 0)
                    or not run_id
                    or not isinstance(through, int)
                    or through < 0
                ):
                    raise ValueError("Verify run and checkpoint revision")
                if old and (
                    through < old["through"]
                    or (through == old["through"] and run_id != old["run_id"])
                ):
                    raise ValueError("Cannot move the read boundary backwards")
                ref = old["id"] if old else uuid.uuid4().hex
                records.setdefault(ref, [])
                scope, tag, parent = "personal", "T3 checkpoint", ""
            elif action in ("personal", "project", "house"):
                scope = action
                if (scope == "project" and not project) or (scope == "house" and project):
                    raise ValueError("Invalid scope")
                ref = uuid.uuid4().hex
                records[ref] = []
            else:
                raise ValueError("Unknown action")
            if not tag.strip() or not text.strip():
                raise ValueError("Both tag and text are required")
            source = None
            if parent and action != "revise":
                source = require(parent)["rev"]
            elif action == "revise":
                source = old["source_rev"]
            row = dict(
                id=ref,
                rev=len(records[ref]) + 1,
                version=uuid.uuid4().hex,
                author=user,
                time=stamp(),
                scope=scope,
                project=project,
                tag=tag,
                text=text,
                state=state,
                parent=parent,
                source_rev=source,
            )
            if action == "checkpoint":
                row.update(branch=branch, through=through, run_id=run_id)
            records[ref].append(row)
            replace(self.path, cipher.encrypt(json.dumps(records, ensure_ascii=False).encode()))
            return display(row)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "action",
        choices=[
            "personal",
            "project",
            "house",
            "read",
            "brief",
            "changes",
            "list",
            "history",
            "revise",
            "grant",
            "revoke",
            "resume",
            "checkpoint",
        ],
    )
    ap.add_argument("--thread")
    ap.add_argument("--through", type=int)
    ap.add_argument("--who", required=True)
    ap.add_argument("--project")
    for name in ["tag", "ref", "target", "query", "parent"]:
        ap.add_argument("--" + name, default="")
    ap.add_argument("--state", default="draft")
    ap.add_argument("--rev", type=int)
    args = vars(ap.parse_args())
    memory = Memory()
    thread = args.pop("thread")
    through = args.pop("through")
    if args["action"] in ("resume", "checkpoint"):
        import continuity

        opts = memory, args["who"], args["project"], thread
        if args["action"] == "resume":
            answer = continuity.inspect_branch(*opts)[0]
        else:
            body = sys.stdin.buffer.read().decode("utf-8-sig").strip()
            answer = continuity.checkpoint(*opts, through, args["rev"], body)
        print(json.dumps(answer, ensure_ascii=False, indent=2))
        return
    if args["action"] == "brief" and (thread or os.getenv("T3CODE_THREAD_ID")):
        try:
            import continuity

            print(continuity.hint(memory, args["who"], args["project"], thread), file=sys.stderr)
        except (ValueError, OSError, sqlite3.Error, ImportError) as exc:
            print("dom-continuity · Check T3 manually.", exc, file=sys.stderr)
    if args["action"] in ["personal", "project", "house", "revise"]:
        args["text"] = sys.stdin.buffer.read().decode("utf-8-sig").strip()
    answer = memory.run(args.pop("who"), **args)
    print(json.dumps(answer, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as exc:
        raise SystemExit(str(exc))
