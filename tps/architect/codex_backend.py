from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal

from tps.architect.base import PromptHook, ResponseHook, TopicSelectionRequired
from tps.architect.context import instructions
from tps.architect.openai_backend import _serve_line_input


class CodexBackend:
    """Use the installed Codex CLI and its login, retaining an explicit thread ID."""

    provider = "codex"

    async def serve(self, websocket, cwd: str, model: str,
                    on_prompt: PromptHook | None = None,
                    on_response: ResponseHook | None = None) -> None:
        command = shutil.which(os.environ.get("CODEX_COMMAND", "codex"))
        if not command:
            await websocket.send_text("Codex CLI not found in PATH.\r\n")
            await websocket.close(code=1011)
            return
        thread_id = None
        await websocket.send_text(
            f"Codex Telco Architect ({model or 'CLI default'})\r\n"
            "Type a question and press Enter.\r\n\r\n> "
        )

        async def answer(prompt: str) -> None:
            nonlocal thread_id
            proc = None
            try:
                routed = await on_prompt(prompt) if on_prompt else prompt
                # Keep credentials and prompts out of shell parsing and process arguments.
                args = [command, "exec", "--json", "--skip-git-repo-check",
                        "--sandbox", "read-only"]
                if model:
                    args += ["--model", model]
                if thread_id:
                    args += ["resume", thread_id]
                else:
                    routed = instructions(cwd, "Codex") + "\n\n" + routed
                args += ["-"]
                proc = await asyncio.create_subprocess_exec(
                    *args, cwd=cwd, stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    start_new_session=True,
                )
                stdout, _stderr = await asyncio.wait_for(
                    proc.communicate(routed.encode()), timeout=300,
                )
                messages = []
                failed = proc.returncode != 0
                for line in stdout.decode(errors="replace").splitlines():
                    event = json.loads(line)
                    if event.get("type") == "thread.started":
                        thread_id = event["thread_id"]
                    elif event.get("type") in ("turn.failed", "error"):
                        failed = True
                    elif event.get("type") == "item.completed":
                        item = event.get("item", {})
                        if item.get("type") == "agent_message" and item.get("text"):
                            messages.append(item["text"])
                if failed or not messages:
                    raise RuntimeError("Codex did not complete a response")
                text = "\n\n".join(messages)
                if on_response:
                    await on_response(text)
                await websocket.send_text("\r\nArchitect:\r\n" + text.replace("\n", "\r\n"))
            except TopicSelectionRequired as exc:
                await websocket.send_text(f"\r\n{exc}\r\n")
            except (OSError, RuntimeError, ValueError, asyncio.TimeoutError):
                # Raw CLI diagnostics can include credentials or partner prompt content.
                await websocket.send_text(
                    "\r\nCodex request failed. Check CLI login (`codex login`), "
                    "model access, and connectivity.\r\n"
                )
            finally:
                if proc is not None and proc.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    await proc.wait()
            await websocket.send_text("\r\n\r\n> ")

        # Keep receiving while Codex works so ending a browser session cancels its process.
        queue = asyncio.Queue()

        class QueuedSocket:
            async def receive(self):
                return await queue.get()

            async def send_text(self, text):
                await websocket.send_text(text)

        worker = asyncio.create_task(_serve_line_input(QueuedSocket(), answer))
        try:
            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                await queue.put(msg)
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
