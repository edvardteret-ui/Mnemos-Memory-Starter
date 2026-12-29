"""Read only T3 run metadata. The owner checks messages separately with t3_thread_read."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path.home() / ".t3/userdata/statev2.sqlite"


def bindings(team):
    result = {}

    def bind(tid, key):
        if tid in result and result[tid] != key:
            raise ValueError("Conflicting owners for this thread")
        result[tid] = key

    for who, tid in team.get("homes", {}).items():
        bind(tid, (who, None))
    for code, project in team["projects"].items():
        for s in project["sections"]:
            if s.get("thread"):
                bind(s["thread"], (s["owner"], code))
    return result


def identify(team, who, project, thread=None, current=None):
    owners = bindings(team)
    if current is None:
        current = os.getenv("T3CODE_THREAD_ID")
    if thread and current and thread != current:
        raise ValueError("Thread differs from the active T3 thread")
    tid = current or thread
    if not tid or owners.get(tid) != (who, project):
        raise ValueError("No matching owner, thread and project in the registry")
    return tid


def metadata(tid, path=DB):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)) as con:
        con.execute("PRAGMA query_only=ON")
        rows = con.execute(
            """
            SELECT ordinal,run_id,coalesce(provider_instance_id,provider,'?'),
                   coalesce(json_extract(payload_json,'$.modelSelection.model'),'?'),status
            FROM orchestration_v2_projection_runs
            WHERE thread_id=? ORDER BY ordinal""",
            (tid,),
        ).fetchall()
    if not rows:
        raise ValueError("T3 run metadata unavailable")
    return rows


def overview(rows, marker=None):
    if not rows:
        raise ValueError("No runs")
    start = 0
    if marker:
        start = next(
            (i for i, x in enumerate(rows) if x[:2] == (marker["through"], marker["run_id"])), None
        )
        if start is None:
            raise ValueError("Checkpoint missing from this history. Review manually.")
    # Re-read the boundary run as the answer or late user input may follow the mark.
    spans = []
    breaks = []
    interrupted = []
    for ordinal, _, provider, model, status in rows[start:]:
        if spans and ordinal != spans[-1]["end"] + 1:
            breaks.append([spans[-1]["end"], ordinal])
        if status in ("interrupted", "failed", "cancelled", "rolled_back"):
            interrupted.append(ordinal)
        if (
            spans
            and (provider, model) == (spans[-1]["provider"], spans[-1]["model"])
            and ordinal == spans[-1]["end"] + 1
        ):
            spans[-1]["end"] = ordinal
        else:
            spans.append(dict(start=ordinal, end=ordinal, provider=provider, model=model))
    return dict(
        through=rows[-1][0],
        from_run=rows[start][0],
        first=marker is None,
        spans=spans,
        gaps_between=breaks,
        interrupted=interrupted,
        switches=sum(
            (a["provider"], a["model"]) != (b["provider"], b["model"])
            for a, b in zip(spans, spans[1:])
        ),
    )


def inspect_branch(memory, who, project, thread=None):
    tid = identify(memory.team, who, project, thread)
    marker = memory.run(who, "anchor", project=project, branch=tid)
    rows = metadata(tid)
    report = overview(rows, marker)
    if not marker:
        report["prior_branches"] = memory.run(who, "previous", project=project, branch=tid)
    report.update(
        thread=tid,
        owner=who,
        project=project,
        revision=marker["rev"] if marker else 0,
        checkpoint=marker["text"] if marker else None,
    )
    return report, rows[-1][1]


def checkpoint(memory, who, project, thread, through, rev, text):
    info, run_id = inspect_branch(memory, who, project, thread)
    if through != info["through"] or rev != info["revision"]:
        raise ValueError("Run or checkpoint changed. Repeat resume.")
    if not text.strip() or len(text) > 1500:
        raise ValueError("Provide a handoff of 1 to 1500 characters.")
    return memory.run(
        who,
        "checkpoint",
        project=project,
        branch=info["thread"],
        through=through,
        run_id=run_id,
        rev=rev,
        text=text,
        state="verified",
    )


def hint(memory, who, project, thread=None):
    info, _ = inspect_branch(memory, who, project, thread)
    spans = info["spans"]
    recent = " → ".join(f"{s['start']}–{s['end']} {s['provider']}/{s['model']}" for s in spans[-4:])
    prefix = "First review" if info["first"] else "Resuming"
    if info["switches"]:
        prefix += " · provider or model switch"
    if info["gaps_between"]:
        prefix += " · gaps"
    if info["interrupted"]:
        prefix += " · interrupted or failed runs"
    action = (
        "review recent decisions and transitions"
        if info["first"]
        else f"review T3 starting at run {info['from_run']}"
    )
    return f"{prefix}. {recent}. dom-continuity → resume, {action}."
