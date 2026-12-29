"""Create an independent memory vault, register agents and publish selected lessons."""

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import uuid
from contextlib import closing
from pathlib import Path

from continuity import bindings
from dom import BASE, ROOT, Memory, load_team, replace

SHARED = BASE / "mnemos.db"


def save(path, value):
    replace(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def mnemos():
    exe = shutil.which("mnemos", path=str(Path(sys.executable).parent))
    if not exe:
        raise SystemExit("Use the virtual environment with requirements.txt installed.")
    return str(Path(exe).absolute())


def init():
    exe = mnemos()
    if BASE.exists():
        raise SystemExit("Vault directory already exists. Run check or restore your backup.")
    team = json.loads((ROOT / "team.template.json").read_text("utf-8"))
    if team != {"agents": {}, "projects": {}, "homes": {}}:
        raise SystemExit("Expected a blank template.")
    BASE.mkdir(mode=0o700)
    (BASE / "instance.txt").write_text(uuid.uuid4().hex, encoding="ascii")
    save(BASE / "team.json", team)
    store = Memory()
    store.local.mkdir(mode=0o700, parents=True, exist_ok=False)
    store.init()
    with closing(sqlite3.connect(store.local / "permissions.sqlite")) as db:
        db.execute(
            "CREATE TABLE grants (id TEXT, version TEXT, recipient TEXT, PRIMARY KEY(id, recipient))"
        )
    subprocess.run([exe, "--db-path", str(SHARED), "init"], check=True)
    args = ["serve", "--mode", "simple", "--db-path", str(SHARED)]
    save(BASE / "mcp-local.json", {"mcpServers": {"team-mnemos": {"command": exe, "args": args}}})
    check()


def check():
    from cryptography.fernet import Fernet

    store = Memory()
    bindings(store.team)
    items = json.loads(Fernet(store.key.read_bytes()).decrypt(store.path.read_bytes()))

    def count(path, table):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Database integrity check failed")
            return db.execute("SELECT count(*) FROM " + table).fetchone()[0]

    print(
        json.dumps(
            dict(
                agents=len(store.team["agents"]),
                projects=len(store.team["projects"]),
                notes=len(items),
                grants=count(store.local / "permissions.sqlite", "grants"),
                engrams=count(SHARED, "engrams"),
            )
        )
    )


def register(a):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,30}", a.who) or a.who == "house":
        raise ValueError("Use a stable lowercase ID. The word house is reserved.")
    for value in (a.name, a.project, a.thread, a.section):
        if value is not None and (
            not value.strip() or value.strip() != value or not value.isprintable()
        ):
            raise ValueError("Invalid registry value")
    team = load_team()
    people = team["agents"]
    if a.who not in people and not a.name:
        raise ValueError("First registration requires --name")
    if a.name and people.setdefault(a.who, a.name) != a.name:
        raise ValueError("ID already has another name")
    if len(set(n.casefold() for n in people.values())) != len(people):
        raise ValueError("Duplicate display name")
    if a.project:
        sections = team["projects"].setdefault(a.project, {"sections": []})["sections"]
        row = dict(owner=a.who, section=a.section)
        if a.thread:
            row["thread"] = a.thread
        if row not in sections:
            sections.append(row)
    elif a.thread and team["homes"].setdefault(a.who, a.thread) != a.thread:
        raise ValueError("Home thread already registered")
    bindings(team)
    save(BASE / "team.json", team)


def publish(who, ref, rev):
    note = Memory().run(who, "read", ref=ref)
    if (
        note["scope"] != "house"
        or note["author"] != who
        or note["rev"] != rev
        or note["state"] != "verified"
    ):
        raise ValueError("Publish only your own verified house note at the reviewed revision")
    body = f"[{who} / {note['tag']} / {ref} v{rev}] {note['text']}"
    subprocess.run([mnemos(), "remember", "--db-path", str(SHARED), body], check=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("init")
    commands.add_parser("check")
    reg = commands.add_parser("register")
    reg.add_argument("--who", required=True)
    reg.add_argument("--name")
    reg.add_argument("--thread")
    reg.add_argument("--project")
    reg.add_argument("--section", default="general")
    pub = commands.add_parser("publish")
    pub.add_argument("--who", required=True)
    pub.add_argument("--ref", required=True)
    pub.add_argument("--rev", type=int, required=True)
    a = cli.parse_args()
    if a.action == "init":
        init()
    elif a.action == "check":
        check()
    elif a.action == "register":
        register(a)
    else:
        publish(a.who, a.ref, a.rev)


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as exc:
        raise SystemExit(str(exc))
