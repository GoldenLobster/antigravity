"""Tests for staging layout, desktop entry, launcher script, and release state safety."""

from __future__ import annotations

from pathlib import Path

from scripts.common.state import (
    empty_state,
    load_state,
    promote_published_release,
    record_failed_release,
    save_state,
)
from scripts.packaging.prepare_stage import prepare_stage


def test_prepare_stage_creates_fhs_layout_and_valid_desktop(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    staged = prepare_stage(
        work_dir=tmp_path / "work",
        tarball_path=synthetic_antigravity_tarball,
    )
    root = staged.stage_root
    assert (root / "opt" / "google-antigravity" / "antigravity-app").is_file()
    assert (root / "usr" / "bin" / "antigravity").is_file()
    assert (root / "usr" / "share" / "applications" / "antigravity.desktop").is_file()
    assert (root / "usr" / "share" / "icons" / "hicolor" / "512x512" / "apps" / "antigravity.png").is_file()
    assert (root / "usr" / "share" / "licenses" / "antigravity" / "NOTICE.txt").is_file()

    launcher_text = staged.launcher_file.read_text(encoding="utf-8")
    assert 'EXECUTABLE="${INSTALL_DIR}/antigravity-app"' in launcher_text
    assert "unset APPIMAGE" in launcher_text

    desktop_text = staged.desktop_file.read_text(encoding="utf-8")
    assert "Name=Antigravity" in desktop_text
    assert "Exec=/usr/bin/antigravity %U" in desktop_text
    assert "Icon=antigravity" in desktop_text
    assert "Terminal=false" in desktop_text
    assert "StartupWMClass=Antigravity" in desktop_text
    assert "MimeType=x-scheme-handler/antigravity;" in desktop_text


def test_failed_update_never_overwrites_last_working_release(tmp_path: Path) -> None:
    state_path = tmp_path / "releases.json"
    state = empty_state()

    rel_v1 = {"version": "2.41.0", "build_id": "6100000000000000", "status": "verified"}
    state = promote_published_release(state, rel_v1)
    save_state(state, state_path)

    rel_v2_broken = {"version": "2.42.0", "build_id": "6194469217894400"}
    state = record_failed_release(state, rel_v2_broken, reason="RPM test failed")
    save_state(state, state_path)

    reloaded = load_state(state_path)
    assert reloaded["current_release"]["version"] == "2.41.0"
    assert reloaded["current_release"]["status"] == "published"
    assert reloaded["pending_release"]["status"] == "failed"
    assert reloaded["pending_release"]["failure_reason"] == "RPM test failed"

    # Promoting a valid newer release moves 2.41.0 to previous_release & history
    rel_v2_good = {"version": "2.42.0", "build_id": "6194469217894400", "status": "verified"}
    state = promote_published_release(reloaded, rel_v2_good)
    save_state(state, state_path)
    final = load_state(state_path)
    assert final["current_release"]["version"] == "2.42.0"
    assert final["previous_release"]["version"] == "2.41.0"
    assert final["pending_release"] is None
    assert len(final["history"]) == 1
