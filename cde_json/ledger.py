# SPDX-License-Identifier: Apache-2.0
"""Immutable append-only lifecycle event ledger (_history/events.jsonl + SQLite index)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any

from cde_json.models import LifecycleEvent, ProjectSpine
from cde_json.normalize import stable_id


def write_history_ledger(spine: ProjectSpine, history_dir: str | Path) -> dict[str, Any]:
    """Append new events to _history/events.jsonl (idempotent by event_id) and rebuild SQLite index."""
    hdir = Path(history_dir)
    hdir.mkdir(parents=True, exist_ok=True)
    jsonl_path = hdir / "events.jsonl"
    db_path = hdir / "cde_history.db"

    existing_ids: set[str] = set()
    existing_events: list[dict[str, Any]] = []
    if jsonl_path.is_file():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            eid = rec.get("event_id", "")
            if eid and eid not in existing_ids:
                existing_ids.add(eid)
                existing_events.append(rec)

    new_events: list[dict[str, Any]] = []
    for ev in spine.events:
        d = ev.to_dict()
        if d["event_id"] not in existing_ids:
            existing_ids.add(d["event_id"])
            new_events.append(d)

    for ev in _changes_since_last_run(spine, db_path, existing_events, new_events):
        new_events.append(ev.to_dict())

    if new_events:
        with jsonl_path.open("a", encoding="utf-8") as fh:
            for rec in new_events:
                fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")

    all_events = existing_events + new_events
    _rebuild_sqlite(db_path, spine, all_events)
    return {
        "events_jsonl": str(jsonl_path),
        "sqlite_db": str(db_path),
        "appended_events": len(new_events),
        "total_events": len(all_events),
    }


def _changes_since_last_run(
    spine: ProjectSpine, db_path: Path, known: list[dict[str, Any]], new: list[dict[str, Any]]
) -> list[LifecycleEvent]:
    """A register that now gives the same revision another status: the events of one run cannot show that."""
    before: dict[tuple[str, str, str], str] = {}
    for e in known:      # for a revision that had no status in the last run, and when the index is missing
        if e.get("event_type") in ("container_created", "revision_uploaded", "status_changed") and e.get("to_state") not in (None, "", "Unknown"):
            before[e.get("container_id", ""), e.get("revision_id", ""), e.get("cde_source_id", "")] = e["to_state"]
    if not before:
        return []
    try:
        conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            for *key, status in conn.execute("SELECT container_id, revision_id, cde_source_id, status FROM revisions ORDER BY rowid"):
                if status not in (None, "", "Unknown"):
                    before[tuple(key)] = status
        finally:
            conn.close()
    except sqlite3.Error:
        pass

    now = {(c.container_id, r.revision_id, r.cde_source_id): (r, c) for c in spine.containers for r in c.revisions}
    out: list[LifecycleEvent] = []
    for key, (rev, container) in now.items():
        old = before.get(key, rev.status)
        if old == rev.status or rev.status in ("", "Unknown"):
            continue
        changes = [e for e in known + new if e.get("event_type") == "status_changed"
                   and (e.get("container_id"), e.get("revision_id"), e.get("cde_source_id")) == key]
        if any(e in new and e.get("to_state") == rev.status for e in changes):
            continue
        out.append(
            LifecycleEvent(
                event_id=stable_id("ev", spine.project_id, *key, "status_changed_between_runs", old, rev.status, len(changes)),
                event_type="status_changed",
                timestamp=spine.generated_at,
                project_id=spine.project_id,
                container_id=container.container_id,
                revision_id=rev.revision_id,
                cde_source_id=rev.cde_source_id,
                actor=rev.approved_by or rev.reviewed_by or rev.uploaded_by,
                phase=rev.phase,
                from_state=old,
                to_state=rev.status,
                details={"noticed": "between two runs; the timestamp is the time of this run"},
            )
        )
    return out


def _rebuild_sqlite(db_path: Path, spine: ProjectSpine, all_events: list[dict[str, Any]]) -> None:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE containers (
            container_id TEXT PRIMARY KEY,
            project_id TEXT,
            title TEXT,
            discipline TEXT,
            document_type TEXT,
            level TEXT,
            current_phase TEXT,
            current_status TEXT,
            current_suitability TEXT,
            current_revision TEXT,
            current_sha256 TEXT,
            revision_count INTEGER
        );
        CREATE TABLE revisions (
            container_id TEXT,
            revision_id TEXT,
            cde_source_id TEXT,
            status TEXT,
            suitability TEXT,
            raw_status TEXT,
            phase TEXT,
            sha256 TEXT,
            uploaded_at TEXT,
            uploaded_by TEXT,
            review_outcome TEXT
        );
        CREATE TABLE events (
            event_id TEXT PRIMARY KEY,
            event_type TEXT,
            timestamp TEXT,
            project_id TEXT,
            container_id TEXT,
            revision_id TEXT,
            cde_source_id TEXT,
            actor TEXT,
            phase TEXT,
            from_state TEXT,
            to_state TEXT,
            details_json TEXT
        );
        CREATE INDEX idx_events_container ON events(container_id, timestamp);
        CREATE INDEX idx_events_type ON events(event_type);
        """
    )

    for c in spine.containers:
        cur.execute(
            "INSERT OR REPLACE INTO containers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                c.container_id,
                spine.project_id,
                c.title,
                c.discipline,
                c.document_type,
                c.level,
                c.current_phase,
                c.current_status,
                c.current_suitability,
                c.current_revision,
                c.current_sha256,
                len(c.revisions),
            ),
        )
        for r in c.revisions:
            cur.execute(
                "INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    r.container_id,
                    r.revision_id,
                    r.cde_source_id,
                    r.status,
                    r.suitability,
                    r.raw_status,
                    r.phase,
                    r.sha256,
                    r.uploaded_at,
                    r.uploaded_by,
                    r.review_outcome,
                ),
            )

    for ev in all_events:
        cur.execute(
            "INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ev.get("event_id", ""),
                ev.get("event_type", ""),
                ev.get("timestamp", ""),
                ev.get("project_id", ""),
                ev.get("container_id", ""),
                ev.get("revision_id", ""),
                ev.get("cde_source_id", ""),
                ev.get("actor", ""),
                ev.get("phase", ""),
                ev.get("from_state", ""),
                ev.get("to_state", ""),
                json.dumps(ev.get("details", {}), ensure_ascii=False, sort_keys=True),
            ),
        )
    conn.commit()
    conn.close()


def read_history_summary(history_dir: str | Path, container_id: str | None = None) -> dict[str, Any]:
    """Read lifecycle history events from _history/cde_history.db in read-only mode."""
    db_path = Path(history_dir) / "cde_history.db"
    if not db_path.is_file():
        return {"error": f"History DB not found: {db_path}", "events": []}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    if container_id:
        rows = cur.execute(
            "SELECT * FROM events WHERE container_id = ? ORDER BY timestamp, event_id",
            (container_id,),
        ).fetchall()
    else:
        rows = cur.execute("SELECT * FROM events ORDER BY timestamp, event_id").fetchall()
    events = [dict(r) for r in rows]
    total_containers = cur.execute("SELECT COUNT(*) FROM containers").fetchone()[0]
    conn.close()
    return {
        "history_db": str(db_path),
        "container_count": total_containers,
        "event_count": len(events),
        "events": events,
    }
