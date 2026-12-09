import uuid

import pytest

from tps.architect.config import ArchitectConfig, provider_catalog
from tps.architect.service import backend_for
from tps.architect.claude_backend import ClaudeBackend
from tps.architect.openai_backend import OpenAIBackend


def test_provider_config_defaults_to_codex(monkeypatch):
    monkeypatch.delenv("AI_PROVIDER", raising=False)
    monkeypatch.setenv("CODEX_MODEL", "test-model")
    config = ArchitectConfig.from_env()
    assert config.provider == "codex"
    assert config.model == "test-model"


def test_provider_config_supports_claude(monkeypatch):
    monkeypatch.setenv("CLAUDE_MODEL", "claude-test")
    config = ArchitectConfig.from_env(provider="claude")
    assert config.model == "claude-test"
    assert isinstance(backend_for(config), ClaudeBackend)


def test_provider_config_rejects_unknown_provider():
    with pytest.raises(ValueError, match="Unsupported AI provider"):
        ArchitectConfig.from_env(provider="unknown")


def test_openai_backend_selected():
    config = ArchitectConfig.from_env(provider="openai")
    assert isinstance(backend_for(config), OpenAIBackend)


def test_provider_catalog_does_not_expose_credentials(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-value")
    rows = provider_catalog()
    assert {row["id"] for row in rows} == {"codex", "openai", "claude"}
    assert all("secret-test-value" not in str(row) for row in rows)


def test_claude_disconnect_finalizes_pending_audit_without_session_end_hook(client, monkeypatch):
    from tps import app as app_module

    partner = client.post("/api/partners", data={"name": "Claude Audit"}).json()
    path = client.post(f"/api/partners/{partner['id']}/generate").json()["path"]
    monkeypatch.setattr("shutil.which", lambda command: "/bin/claude")

    async def serve(self, websocket, cwd, model, *, on_prompt, on_response, session_id):
        assert cwd == path
        assert str(uuid.UUID(session_id)) == session_id
        await websocket.send_text(session_id)
        await websocket.receive()

    monkeypatch.setattr(ClaudeBackend, "serve", serve)
    with client.websocket_connect(f"/ws/terminal/{partner['id']}?provider=claude") as ws:
        session_id = ws.receive_text()
        payload = {"cwd": path, "session_id": session_id}
        for prompt in ("create a new topic called Audit", "Continue"):
            response = client.post("/hooks/prompt-submit", json={**payload, "prompt": prompt})
            response.raise_for_status()
        client.post("/hooks/stop", json={**payload, "last_assistant_message": "Completed answer"}).raise_for_status()
        client.post("/hooks/prompt-submit", json={**payload, "prompt": "One last question"}).raise_for_status()

    session = app_module.db.get_topic_session_by_claude_id(session_id)
    assert session["ended_at"]
    interactions = app_module.db.list_topic_interactions(session["active_topic_id"])
    assert {row["prompt"]: row["response"] for row in interactions} == {
        "create a new topic called Audit": "[interrupted before response completed]",
        "Continue": "Completed answer",
        "One last question": "[session ended before response completed]",
    }
    assert all(row["completed_at"] for row in interactions)
