import json
from pathlib import Path

import pytest
from tps.skill_gen import generate_skill, _render_releases_md, _render_support_exceptions_md


RELEASES = [
    {"release_name": "25R3", "ocp_version": "4.17", "release_status": "ga",
     "ga_date": "2025-01-01", "eol_date": "2026-01-01", "partner_build": "25.3.0",
     "doc_url": "https://docs.example.com"},
]

DOMAINS = [{"id": "d1", "name": "networking"}]

TICKETS = [
    {"ecops_key": "ECOPS-100", "summary": "SRIOV deviation", "resolution": "Support Exception",
     "release_name": "25R3", "domain_name": "networking", "labels": ""},
    {"ecops_key": "ECOPS-101", "summary": "Another issue", "resolution": "",
     "release_name": None, "domain_name": "networking", "labels": ""},
]


def test_render_releases_has_header():
    md = _render_releases_md("TestCo", "testco", RELEASES)
    assert "# TestCo — Release Quick Reference" in md


def test_render_releases_release_mapping():
    md = _render_releases_md("TestCo", "testco", RELEASES)
    assert "Release-to-OCP mapping" in md
    assert "25R3" in md
    assert "4.17" in md


def test_render_releases_empty():
    md = _render_releases_md("TestCo", "testco", [])
    assert "# TestCo" in md


def test_render_releases_per_release_operators():
    release_operators = [
        {"release_name": "25R3", "operator_name": "sriov-network-operator",
         "pinned_version": "4.17.0-202501"},
    ]
    md = _render_releases_md("TestCo", "testco", RELEASES,
                             release_operators=release_operators)
    assert "Per-release operator versions" in md
    assert "sriov-network-operator" in md
    assert "4.17.0-202501" in md


def test_render_support_exceptions_has_header():
    md = _render_support_exceptions_md("TestCo", TICKETS, DOMAINS, RELEASES)
    assert "# TestCo — Support Exceptions" in md


def test_render_support_exceptions_resolved_section():
    md = _render_support_exceptions_md("TestCo", TICKETS, DOMAINS, RELEASES)
    assert "Support Exception" in md
    assert "ECOPS-100" in md


def test_render_support_exceptions_open_section():
    md = _render_support_exceptions_md("TestCo", TICKETS, DOMAINS, RELEASES)
    assert "ECOPS-101" in md


def test_render_support_exceptions_no_tickets():
    md = _render_support_exceptions_md("TestCo", [], DOMAINS, RELEASES)
    assert "# TestCo" in md


def test_generate_skill_includes_claude_lifecycle_hooks(db, partner, tmp_path, monkeypatch):
    monkeypatch.setenv("AI_ARCHITECT_PORT", "9123")
    out_dir = generate_skill(db, partner["id"], output_dir=tmp_path)
    assert (out_dir / "CLAUDE.md").read_text() == (out_dir / "OPENAI.md").read_text()
    settings = json.loads((out_dir / ".claude" / "settings.json").read_text())
    hooks = settings["hooks"]
    assert set(hooks) == {"SessionStart", "UserPromptSubmit", "Stop", "SessionEnd"}
    assert "localhost:9123/hooks/session-start" in str(hooks["SessionStart"])
    for groups in hooks.values():
        [hook] = groups[0]["hooks"]
        assert hook["headers"] == {"X-Architect-Hook-Token": "$AI_ARCHITECT_HOOK_TOKEN"}
        assert hook["allowedEnvVars"] == ["AI_ARCHITECT_HOOK_TOKEN"]
    assert hooks["UserPromptSubmit"][0]["hooks"][0]["onFailure"] == "block"


def test_generated_context_ignores_installed_tps_settings(db, partner, tmp_path, monkeypatch):
    monkeypatch.delenv("AI_ARCHITECT_PORT", raising=False)
    monkeypatch.delenv("AI_ARCHITECT_WORKSPACE", raising=False)
    monkeypatch.setenv("TPS_PORT", "8771")
    monkeypatch.setenv("TPS_WORKSPACE", "/installed-tps-workspace")
    out_dir = generate_skill(db, partner["id"], output_dir=tmp_path)
    settings = (out_dir / ".claude" / "settings.json").read_text()
    context = (out_dir / "SKILL.md").read_text()
    assert "localhost:8871/hooks/" in settings
    assert "localhost:8771" not in settings
    assert "/installed-tps-workspace" not in context
    assert "work/workspace/topics/TOPIC_ID" in context


@pytest.mark.parametrize("failure_point", ["render", "publish", "audit"])
def test_failed_regeneration_preserves_context_and_version(db, partner, tmp_path, monkeypatch, failure_point):
    destination = generate_skill(db, partner["id"], output_dir=tmp_path)
    old_files = {path.relative_to(destination): path.read_bytes()
                 for path in destination.rglob("*") if path.is_file()}
    old_version = db.get_partner(partner["id"])["skill_version"]
    db.create_knowledge(partner["id"], "configuration", "New finding")
    rename = Path.rename

    def fail(*args, **kwargs):
        raise OSError("injected generation failure")

    def rename_with_failure(path, target):
        if target == destination and path.name == destination.name:
            fail()
        return rename(path, target)

    with monkeypatch.context() as patch:
        if failure_point == "render":
            patch.setattr("tps.skill_gen._render_support_exceptions_md", fail)
        elif failure_point == "publish":
            patch.setattr(Path, "rename", rename_with_failure)
        else:
            patch.setattr(db, "_log", fail)
        with pytest.raises(OSError, match="injected generation failure"):
            generate_skill(db, partner["id"], output_dir=tmp_path)

    assert {path.relative_to(destination): path.read_bytes()
            for path in destination.rglob("*") if path.is_file()} == old_files
    assert db.get_partner(partner["id"])["skill_version"] == old_version
    assert not list(tmp_path.glob(f".{destination.name}*"))

    assert generate_skill(db, partner["id"], output_dir=tmp_path) == destination
    assert "New finding" in (destination / "reference" / "knowledge.md").read_text()
    assert db.get_partner(partner["id"])["skill_version"] == old_version + 1
    activity = db.list_activity(partner_id=partner["id"])
    assert sum(item["action"] == "skill_generated" for item in activity) == 2
    assert not list(tmp_path.glob(f".{destination.name}*"))
