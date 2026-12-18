"""Machine-readable release state management (`data/releases.json`).

Ensures atomic updates and guarantees that a failed build or verification never
overwrites the last known working release.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_STATE_PATH = Path("data/releases.json")


def utc_now_iso() -> str:
    """Return current UTC timestamp in RFC 3339 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def empty_state() -> Dict[str, Any]:
    """Return an empty initial release state document."""
    return {
        "schema_version": 1,
        "project": "linux-antigravity",
        "current_release": None,
        "previous_release": None,
        "pending_release": None,
        "last_checked_at": None,
        "last_check_status": None,
        "history": [],
    }


def load_state(path: Path = DEFAULT_STATE_PATH) -> Dict[str, Any]:
    """Load `releases.json`, returning an empty state if it does not yet exist."""
    if not path.is_file():
        return empty_state()
    with open(path, "r", encoding="utf-8") as fp:
        data = json.load(fp)
    if not isinstance(data, dict):
        raise ValueError(f"State file {path} must contain a JSON object")
    return data


def save_state(state: Dict[str, Any], path: Path = DEFAULT_STATE_PATH) -> None:
    """Atomically write `releases.json` using a temporary file + `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as fp:
        json.dump(state, fp, indent=2, sort_keys=False)
        fp.write("\n")
        fp.flush()
        os.fsync(fp.fileno())
    os.replace(tmp_path, path)


def record_check_result(
    state: Dict[str, Any],
    *,
    status: str,
    checked_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Update check metadata without altering `current_release`."""
    updated = dict(state)
    updated["last_checked_at"] = checked_at or utc_now_iso()
    updated["last_check_status"] = status
    return updated


def record_pending_release(
    state: Dict[str, Any],
    release_record: Dict[str, Any],
) -> Dict[str, Any]:
    """Record a detected/in-progress release without overwriting `current_release`."""
    updated = dict(state)
    pending = dict(release_record)
    pending.setdefault("status", "pending")
    pending.setdefault("detected_at", utc_now_iso())
    updated["pending_release"] = pending
    return updated


def record_failed_release(
    state: Dict[str, Any],
    release_record: Dict[str, Any],
    reason: str,
) -> Dict[str, Any]:
    """Mark a candidate release as failed while preserving `current_release` intact."""
    updated = dict(state)
    failed = dict(release_record)
    failed["status"] = "failed"
    failed["failure_reason"] = reason
    failed["failed_at"] = utc_now_iso()
    updated["pending_release"] = failed
    return updated


def promote_published_release(
    state: Dict[str, Any],
    release_record: Dict[str, Any],
    *,
    published_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Promote a fully validated release to `current_release` and archive the prior one."""
    if release_record.get("status") not in (None, "published", "verified"):
        raise ValueError(
            f"Cannot promote release with status {release_record.get('status')!r}"
        )

    updated = dict(state)
    previous = updated.get("current_release")

    published = dict(release_record)
    published["status"] = "published"
    published["published_at"] = published_at or utc_now_iso()

    if previous and (
        previous.get("version") != published.get("version")
        or previous.get("build_id") != published.get("build_id")
    ):
        updated["previous_release"] = previous
        history = list(updated.get("history", []))
        history.insert(0, previous)
        updated["history"] = history[:25]

    updated["current_release"] = published
    updated["pending_release"] = None
    return updated
