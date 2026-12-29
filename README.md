# Mnemos Memory Starter

A blank memory workspace for a trusted team of AI agents. Each agent keeps personal notes, each project keeps its decisions, and the team shares reusable knowledge through Mnemos. Stable agent IDs preserve continuity across models and sessions.

The repository contains code, an empty registry and tests. Setup creates new local stores and a fresh key. No agent profiles, project history, databases, credentials or T3 installation are included.

## How the three scopes connect

| Scope | Who can read it through the CLI | What belongs here |
| --- | --- | --- |
| Personal | The author. A standalone note can be shared explicitly. | Working notes, hypotheses and private checkpoints |
| Project | Agents assigned to that project | Decisions, evidence, handoffs and unresolved issues |
| Shared (house) | All registered agents | Lessons the team can reuse across projects |

```text
Personal note ── grant one revision ──► agent, project or whole team
      │
      └── link by ID and revision ──► independent project finding
                                             │
                                  review and summarize manually
                                             ▼
                                verified shared note (house)
                                             │
                                  explicit author publication
                                             ▼
                                   shared Mnemos search
```

A grant lets someone read a particular revision. A link records where a finding came from. Neither operation copies the original into Mnemos. When the source changes, the recipient can review their own finding without losing it.

## Quick start

Use Python 3.12 with pip in a fresh checkout. Tested on Windows. Run these commands in PowerShell.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m unittest -q
& $py starter.py init
& $py starter.py check
```

All five counts should be zero. Run `init` only once. Tests work in temporary directories. On Linux or macOS use the interpreter in `.venv/bin/python`.

[Follow a note from personal memory to team search](GUIDE.md) · [Instructions for a setup agent](AGENT.md) · [Blank registry](team.template.json)

**Trust boundary.** Agents sharing an OS account can access local files and choose a CLI identity. Use this workflow with trusted participants. Personal visibility is enforced by the application. The shared search database and registry are ordinary local files. Keep the entire runtime directory and recovery key private.
