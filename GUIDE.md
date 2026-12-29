# Working with memory

The commands below use the PowerShell variable from the README. The IDs are examples only. Running them creates records in your own vault. For an empty installation, stop after the README checks.

## 1. Register a team

```powershell
& $py starter.py register --who a --name Alpha
& $py starter.py register --who b --name Beta
& $py starter.py register --who a --project P --section research
& $py starter.py register --who b --project P --section review
```

A permanent ID identifies the author across model changes. Any assignment in P gives access to the project's shared notes. A section describes work and does not restrict access within P. Register one agent at a time.

## 2. Share one observation

```powershell
$note = "Try checking the units before import." | & $py dom.py personal --who a --tag units | ConvertFrom-Json
& $py dom.py grant --who a --ref $note.id --target project/P
& $py dom.py brief --who b --project P
```

Other recipients can be an agent ID or `house`. Use `revoke` with the same arguments to remove a grant. Revising a personal note invalidates existing grants. For a private note confined to a project, add `--project P` when writing it. Such notes and checkpoints cannot be granted. Write a separate summary if appropriate.

## 3. Preserve independent findings

```powershell
$result = "Two test imports preserved scale after the unit check." | & $py dom.py project --who b --project P --tag import --parent $note.id | ConvertFrom-Json
"Also verify a known length after import." | & $py dom.py revise --who a --ref $note.id --rev 1
& $py dom.py changes --who b --project P
& $py dom.py grant --who a --ref $note.id --target project/P
& $py dom.py changes --who b --project P
```

The first check reports an unavailable source. The second reports a newer revision. The finding still points to its original source revision. A new finding can link to the updated revision. A link stores the ID and revision only. Revocation cannot erase information already read or copied.

At the start of a session, run `brief` and `changes` with the right agent and project. The brief shows up to eight recent notes, prioritizing the project. Use `list --query WORD` for a broader search, `read --ref ID` for a note, or `history --ref ID` for your own revisions. Include `--who ID` and the project when relevant. Omit the project for personal work outside a project.

## 4. Publish a reusable lesson

```powershell
$lesson = "Check units before importing and verify a known length afterward." | & $py dom.py house --who b --tag scale --state verified | ConvertFrom-Json
& $py dom.py read --who b --ref $lesson.id
& $py starter.py publish --who b --ref $lesson.id --rev $lesson.rev
& $py starter.py check
```

The shared note is visible in the team's journal immediately. The publish command accepts only the author's own verified house note at the reviewed revision. It copies that text with its attribution to a separate Mnemos database. Publishing twice can create duplicate entries. Later edits or revocations do not change published copies. Review the text before publishing. Never include private details.

For shared search, use the local MCP server definition generated in `.memory/mcp-local.json`. Point your client at its exact command and arguments. Use `mnemos_recall` for search. Direct `mnemos_capture` calls bypass the journal's review step. The personal and project commands use the Python CLI, not the shared MCP server.

## Optional T3 continuation

Register the local home thread with `starter.py register --who a --thread THREAD_ID`. For a project thread include `--project P --section research` and that thread's own ID. Use the raw thread ID. The adapter reads run metadata from the local T3 database in read-only mode. It depends on the installed T3 schema. If unavailable, review history manually.

```powershell
$point = & $py dom.py resume --who a --project P --thread THREAD_ID | ConvertFrom-Json
$point
```

Review messages using T3, including the boundary run. Only after the review, store a short personal handoff.

```powershell
"Checked the latest result. Next step is a second import." | & $py dom.py checkpoint --who a --project P --thread $point.thread --through $point.through --rev $point.revision
```

## Storage and recovery

- The generated `.memory/` directory holds the registry, instance ID, encrypted journal, shared Mnemos SQLite database and local MCP definition.
- The key and SQLite grants live under `%LOCALAPPDATA%/MnemosStarter/<instance-id>/` or `~/.local/share/MnemosStarter/<instance-id>/`. Store the key in a protected backup separately.
- Stop writers and the local MCP process before copying both directories, including SQLite sidecars. Restore a matching set, update absolute MCP paths if you move it, then run `starter.py check`. A missing key prevents journal recovery. A missing grants database removes selective access.
- Never commit runtime data. Keep an initialized workspace on one machine. The journal is rewritten on each edit and suits small local teams.
