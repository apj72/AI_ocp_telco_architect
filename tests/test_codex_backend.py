import asyncio
import json

import pytest

from tps.architect.codex_backend import CodexBackend
from tps.architect.config import ArchitectConfig
from tps.architect.service import backend_for


def test_codex_selection_and_availability(monkeypatch):
    monkeypatch.setenv("CODEX_COMMAND", "my-codex")
    monkeypatch.setenv("CODEX_MODEL", "test-model")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("shutil.which", lambda command: "/bin/my-codex" if command == "my-codex" else None)
    config = ArchitectConfig.from_env(provider="codex")
    assert config.model == "test-model"
    assert config.availability()[0]
    assert isinstance(backend_for(config), CodexBackend)
    assert ArchitectConfig.from_env(provider="codex", model="override").model == "override"


@pytest.mark.parametrize("failure", [False, True])
def test_codex_context_routing_audit_and_resume(tmp_path, monkeypatch, failure):
    (tmp_path / "AI.md").write_text("Partner-specific operator pin")
    calls, inputs, routed, logged, output = [], [], [], [], []

    async def scenario():
        done = asyncio.Event()

        class Socket:
            async def send_text(self, text):
                output.append(text)

            async def receive(self):
                await done.wait()
                return {"type": "websocket.disconnect"}

        class Process:
            returncode = 0

            async def communicate(self, data):
                inputs.append(data.decode())
                events = [{"type": "thread.started", "thread_id": "thread-for-this-browser"}]
                if failure:
                    events.append({"type": "turn.failed", "error": {"message": "secret-token"}})
                    self.returncode = 1
                else:
                    events.append({"type": "item.completed", "item": {
                        "type": "agent_message", "text": "Answer for this topic"}})
                return "\n".join(json.dumps(e) for e in events).encode(), b"secret-token"

        async def spawn(*args, **kwargs):
            calls.append((args, kwargs))
            return Process()

        async def prompt_hook(prompt):
            routed.append(prompt)
            return "Routed topic: " + prompt

        async def response_hook(text):
            logged.append(text)

        async def line_input(socket, answer):
            await answer("First question")
            await answer("Follow up")
            done.set()
            await asyncio.Event().wait()

        monkeypatch.setattr("shutil.which", lambda command: "/bin/codex")
        monkeypatch.setattr("asyncio.create_subprocess_exec", spawn)
        monkeypatch.setattr("tps.architect.codex_backend._serve_line_input", line_input)
        await asyncio.wait_for(CodexBackend().serve(
            Socket(), str(tmp_path), "chosen-model", prompt_hook, response_hook,
        ), timeout=2)

    asyncio.run(scenario())
    assert routed == ["First question", "Follow up"]
    assert "Partner-specific operator pin" in inputs[0]
    assert "Routed topic: First question" in inputs[0]
    assert inputs[1] == "Routed topic: Follow up"
    assert "resume" not in calls[0][0]
    assert calls[1][0][-3:] == ("resume", "thread-for-this-browser", "-")
    assert "chosen-model" in calls[0][0]
    assert "read-only" in calls[0][0]
    assert calls[0][1]["cwd"] == str(tmp_path)
    assert "First question" not in str(calls)
    assert "secret-token" not in "".join(output)
    assert logged == ([] if failure else ["Answer for this topic"] * 2)
    assert ("Codex request failed" in "".join(output)) == failure


def test_codex_disconnect_kills_running_process(tmp_path, monkeypatch):
    killed = []

    async def scenario():
        started = asyncio.Event()

        class Socket:
            async def send_text(self, text):
                pass

            async def receive(self):
                await started.wait()
                return {"type": "websocket.disconnect"}

        class Process:
            pid = 12345
            returncode = None

            async def communicate(self, data):
                started.set()
                await asyncio.Event().wait()

            async def wait(self):
                self.returncode = -9

        async def spawn(*args, **kwargs):
            return Process()

        async def line_input(socket, answer):
            await answer("question")

        monkeypatch.setattr("shutil.which", lambda command: "/bin/codex")
        monkeypatch.setattr("asyncio.create_subprocess_exec", spawn)
        monkeypatch.setattr("os.killpg", lambda pid, sig: killed.append(pid))
        monkeypatch.setattr("tps.architect.codex_backend._serve_line_input", line_input)
        await asyncio.wait_for(CodexBackend().serve(Socket(), str(tmp_path), ""), timeout=2)

    asyncio.run(scenario())
    assert killed == [12345]


def test_codex_websocket_logs_partner_topic(client, tmp_path, monkeypatch):
    import tps.app as app_module
    from tps.skill_gen import generate_skill

    partner = client.post("/api/partners", data={"name": "Codex Test Partner"}).json()
    generate_skill(app_module.db, partner["id"], output_dir=tmp_path / "output")
    monkeypatch.setattr("shutil.which", lambda command: "/bin/codex")
    launches = []

    class Process:
        returncode = 0

        async def communicate(self, data):
            assert "Original user message:" in data.decode()
            if data.endswith(b"create a new topic called Operator pins"):
                return b'{"type":"turn.failed"}', b""
            events = [
                {"type": "thread.started", "thread_id": "only-this-session"},
                {"type": "item.completed", "item": {
                    "type": "agent_message", "text": "Recorded partner response"}},
            ]
            return "\n".join(json.dumps(e) for e in events).encode(), b""

    async def spawn(*args, **kwargs):
        launches.append(args)
        return Process()

    monkeypatch.setattr("asyncio.create_subprocess_exec", spawn)
    with client.websocket_connect(f"/ws/terminal/{partner['id']}?provider=codex") as ws:
        assert "Codex Telco Architect" in ws.receive_text()
        ws.send_bytes(b"Summarize the operator versions\r")
        while "Choose a topic before sending a question." not in ws.receive_text():
            pass
        assert not launches
        ws.send_bytes(b"create a new topic called Operator pins\r")
        while "Codex request failed" not in ws.receive_text():
            pass
        ws.send_bytes(b"Try again\r")
        while "Recorded partner response" not in ws.receive_text():
            pass

    topics = app_module.db.list_topics(partner["id"])
    assert len(topics) == 1
    interactions = app_module.db.list_topic_interactions(topics[0]["id"])
    assert {row["prompt"]: row["response"] for row in interactions} == {
        "create a new topic called Operator pins": "[interrupted before response completed]",
        "Try again": "Recorded partner response",
    }
