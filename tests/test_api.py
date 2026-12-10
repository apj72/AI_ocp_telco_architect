import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from tps.db import Database


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_ARCHITECT_SECRET", "")
    import tps.app as app_module
    db = Database(tmp_path / "partners.db")
    monkeypatch.setattr(app_module, "db", db)
    monkeypatch.setattr(app_module, "_DEFAULT_OUTPUT", tmp_path / "output")
    (tmp_path / "output").mkdir()
    from tps.app import app
    return TestClient(app, raise_server_exceptions=True)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_architect_provider_catalog(client):
    r = client.get("/api/architect/providers")
    assert r.status_code == 200
    assert {p["id"] for p in r.json()["providers"]} == {"codex", "openai", "claude"}


def test_create_partner(client):
    r = client.post("/api/partners", data={"name": "TestCo"})
    assert r.status_code == 201
    assert r.json()["slug"] == "testco"


def test_create_partner_duplicate(client):
    client.post("/api/partners", data={"name": "TestCo"})
    r = client.post("/api/partners", data={"name": "TestCo"})
    assert r.status_code == 409


def test_create_partner_invalid_name(client):
    r = client.post("/api/partners", data={"name": "!!!"})
    assert r.status_code == 400


def test_partner_detail_not_found(client):
    r = client.get("/partner/does-not-exist")
    assert r.status_code == 404


def test_partner_detail_ok(client):
    client.post("/api/partners", data={"name": "TestCo"})
    r = client.get("/partner/testco")
    assert r.status_code == 200
    assert b"TestCo" in r.content


def test_create_release(client):
    p = client.post("/api/partners", data={"name": "TestCo"}).json()
    r = client.post(f"/api/partners/{p['id']}/releases",
                    data={"release_name": "25R3", "ocp_version": "4.17"})
    assert r.status_code == 201
    assert r.json()["release_name"] == "25R3"


def test_delete_release(client):
    p = client.post("/api/partners", data={"name": "TestCo"}).json()
    rel = client.post(f"/api/partners/{p['id']}/releases",
                      data={"release_name": "25R3", "ocp_version": "4.17"}).json()
    r = client.delete(f"/api/releases/{rel['id']}")
    assert r.status_code == 200


def test_create_operator(client):
    p = client.post("/api/partners", data={"name": "TestCo"}).json()
    r = client.post(f"/api/partners/{p['id']}/operators",
                    data={"operator_name": "sriov-network-operator", "channel": "stable-4.17"})
    assert r.status_code == 201
    assert r.json()["operator_name"] == "sriov-network-operator"


def test_operator_version_pins_roundtrip(client):
    p = client.post("/api/partners", data={"name": "TestCo"}).json()
    rel = client.post(f"/api/partners/{p['id']}/releases",
                      data={"release_name": "25R3", "ocp_version": "4.17"}).json()
    op = client.post(f"/api/partners/{p['id']}/operators",
                     data={"operator_name": "sriov-network-operator"}).json()
    # pin
    r = client.post(f"/api/operators/{op['id']}/pins",
                    data={"release_id": rel["id"], "pinned_version": "4.17.0-202501"})
    assert r.status_code == 200
    # get pins
    pins = client.get(f"/api/operators/{op['id']}/pins").json()
    assert len(pins) == 1
    assert pins[0]["pinned_version"] == "4.17.0-202501"
    # delete pin
    r = client.delete(f"/api/operator-pins/{pins[0]['id']}")
    assert r.status_code == 200
    assert client.get(f"/api/operators/{op['id']}/pins").json() == []


def test_create_domain(client):
    p = client.post("/api/partners", data={"name": "TestCo"}).json()
    r = client.post(f"/api/partners/{p['id']}/domains",
                    data={"name": "networking"})
    assert r.status_code == 201
    assert r.json()["name"] == "networking"


def test_add_ticket(client):
    p = client.post("/api/partners", data={"name": "TestCo"}).json()
    r = client.post(f"/api/partners/{p['id']}/tickets",
                    data={"ecops_key": "ECOPS-100", "summary": "Test ticket"})
    assert r.status_code == 201


def test_login_redirect_when_secret_set(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_ARCHITECT_SECRET", "hunter2")
    import importlib, tps.app as app_module
    importlib.reload(app_module)
    db = Database(tmp_path / "partners.db")
    monkeypatch.setattr(app_module, "db", db)
    client = TestClient(app_module.app, raise_server_exceptions=True,
                        follow_redirects=False)
    r = client.get("/")
    assert r.status_code in (302, 307)
    assert "/login" in r.headers["location"]


def test_login_sets_cookie(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_ARCHITECT_SECRET", "hunter2")
    import importlib, tps.app as app_module
    importlib.reload(app_module)
    db = Database(tmp_path / "partners.db")
    monkeypatch.setattr(app_module, "db", db)
    client = TestClient(app_module.app, raise_server_exceptions=True,
                        follow_redirects=False)
    r = client.post("/login", data={"secret": "hunter2"})
    assert r.status_code == 303
    assert "tps_auth" in r.cookies


def test_architect_websocket_requires_login_and_same_origin(client, monkeypatch):
    from tps import app as app_module

    partner = app_module.db.create_partner("Protected Architect", "protected-architect")
    monkeypatch.setattr(app_module, "_SECRET", "test-password")
    path = f"/ws/terminal/{partner['id']}"
    for origin, authenticated in (("http://testserver", False), ("http://other.example", True)):
        if authenticated:
            client.post("/login", data={"secret": "test-password"})
        with pytest.raises(WebSocketDisconnect) as rejected:
            with client.websocket_connect(path, headers={"origin": origin}):
                pytest.fail("WebSocket accepted an unauthorized connection")
        assert rejected.value.code == 1008

    with client.websocket_connect(path, headers={"origin": "http://testserver"}) as ws:
        assert "Skill not generated yet" in ws.receive_text()


def test_claude_token_authenticates_hooks_only(client, monkeypatch):
    from tps import app as app_module

    monkeypatch.setattr(app_module, "_SECRET", "test-password")
    assert client.post("/hooks/session-start", json={}).status_code == 403
    headers = {"X-Architect-Hook-Token": app_module.CLAUDE_HOOK_TOKEN}
    assert client.post("/hooks/session-start", headers=headers, json={}).status_code == 200
    assert client.get("/", headers=headers, follow_redirects=False).status_code == 307


def test_learning_refreshes_changed_documents_and_preserves_unchanged_reviews(client, monkeypatch):
    from tps import app as app_module

    monkeypatch.setattr(app_module, "_SECRET", "")
    db = app_module.db
    partner = db.create_partner("Refresh Partner", "refresh-partner")
    base_url = "https://example.test"
    source = db.create_doc_source(partner["id"], "Source", "web", base_url, "")
    doc_url = base_url + "/blueprint"
    doc = {"url": doc_url, "name": "Blueprint", "modified": "2026-12-09T00:00:00Z"}
    extracted = {"content": "Original extract"}
    monkeypatch.setattr(app_module, "browse_doc_source", lambda *args: {"files": [doc]})
    monkeypatch.setattr(app_module, "fetch_and_extract", lambda *args, **kwargs: extracted)
    path = f"/api/doc-sources/{source['id']}/learn"

    def learn(incremental="true"):
        response = client.post(path, data={"incremental": incremental}).raise_for_status()
        return json.loads(response.text.splitlines()[-1])

    assert learn()["learned"] == 1
    [original] = db.list_learned_docs(partner["id"])
    db.update_learned_doc_status(original["id"], "processed")
    assert learn()["skipped_existing"] == 1
    assert learn(incremental="false")["learned"] == 1
    assert len(db.list_learned_docs_by_status(partner["id"], "processed")) == 1

    doc["modified"] = "2026-12-10T00:00:00Z"
    assert learn()["learned"] == 1
    [changed] = db.list_learned_docs_by_status(partner["id"], "backlog")
    assert changed["id"] == original["id"]
    assert changed["modified_at"] == doc["modified"]

    db.update_learned_doc_status(original["id"], "approved")
    doc.pop("modified")
    extracted["content"] = "Revised extract from an undated source"
    assert learn()["skipped_existing"] == 1
    assert learn(incremental="false")["learned"] == 1
    [changed] = db.list_learned_docs_by_status(partner["id"], "backlog")
    assert changed["content_extract"] == extracted["content"]


def test_context_status_tracks_processed_document_reference(client, monkeypatch):
    from pathlib import Path

    from tps import app as app_module

    monkeypatch.setattr(app_module, "_SECRET", "")
    db = app_module.db
    partner = db.create_partner("Context Freshness", "context-freshness")
    base = f"/api/partners/{partner['id']}"
    doc_url = "https://example.test/blueprint"

    def context_outdated():
        return "skill-outdated-badge" in client.get(base + "/context-status").raise_for_status().text

    def generate_reference():
        result = client.post(base + "/generate").raise_for_status().json()
        return Path(result["path"]) / "reference" / "partner-documents.md"

    document = db.create_or_update_learned_doc(
        partner["id"], None, doc_url, "Blueprint", content_extract="Original extract",
    )
    assert not generate_reference().exists()
    assert not context_outdated()
    db.update_learned_doc_status(document["id"], "approved")
    assert not context_outdated()
    db.update_learned_doc_status(document["id"], "processed")
    assert context_outdated()
    assert "skill-outdated-badge" in client.get(f"/partner/{partner['slug']}").raise_for_status().text

    assert "Original extract" in generate_reference().read_text()
    assert not context_outdated()
    db.create_or_update_learned_doc(
        partner["id"], None, doc_url, "Blueprint", content_extract="Revised extract",
    )
    assert context_outdated()
    assert not generate_reference().exists()
    assert not context_outdated()

    db.update_learned_doc_status(document["id"], "processed")
    assert "Revised extract" in generate_reference().read_text()
    db.delete_learned_doc(document["id"])
    assert context_outdated()


def test_context_exports_only_confirmed_knowledge_and_tracks_review_changes(client, monkeypatch):
    from pathlib import Path

    from tps import app as app_module

    monkeypatch.setattr(app_module, "_SECRET", "")
    partner = app_module.db.create_partner("Knowledge Context", "knowledge-context")
    base = f"/api/partners/{partner['id']}"
    output = Path(client.post(base + "/generate").raise_for_status().json()["path"])
    reference = output / "reference" / "knowledge.md"

    def context_outdated():
        return "skill-outdated-badge" in client.get(base + "/context-status").raise_for_status().text

    def regenerate():
        client.post(base + "/generate").raise_for_status()
        assert not context_outdated()

    source = "https://example.test/validated-finding"
    entry = client.post(base + "/knowledge", data={
        "category": "non_negotiable", "fact": "Review this requirement",
        "status": "pending", "source_url": source, "source_tier": "3",
    }).raise_for_status().json()
    entry_path = f"/api/knowledge/{entry['id']}"
    assert not context_outdated()
    regenerate()
    assert not reference.exists()
    assert "Review this requirement" not in (output / "SKILL.md").read_text()

    client.put(entry_path, data={"status": "confirmed"}).raise_for_status()
    assert context_outdated()
    regenerate()
    assert "Review this requirement" in (output / "SKILL.md").read_text()
    assert f"Source (tier 3): {source}" in reference.read_text()

    client.put(entry_path, data={"detail": "Updated evidence"}).raise_for_status()
    assert context_outdated()
    regenerate()
    assert "Updated evidence" in reference.read_text()
    client.put(entry_path, data={"status": "outdated"}).raise_for_status()
    assert context_outdated()
    regenerate()
    assert not reference.exists()
    assert "Review this requirement" not in (output / "SKILL.md").read_text()
