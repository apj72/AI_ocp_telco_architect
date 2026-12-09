import os
from pathlib import Path
import shutil
import subprocess


def test_stop_does_not_probe_or_kill_another_service_by_port(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    source = Path(__file__).resolve().parents[1] / "scripts" / "stop.sh"
    shutil.copy(source, scripts / "stop.sh")
    tools = tmp_path / "bin"
    tools.mkdir()
    marker = tmp_path / "port-probed"
    # Detect any attempt to look up a port without exposing real process IDs.
    lsof = tools / "lsof"
    lsof.write_text('#!/bin/sh\ntouch "$PROBE_MARKER"\nexit 0\n')
    lsof.chmod(0o755)
    result = subprocess.run(
        ["bash", str(scripts / "stop.sh")], capture_output=True, text=True,
        env={**os.environ, "PATH": str(tools) + os.pathsep + os.environ["PATH"],
             "AI_ARCHITECT_PORT": "8771", "PROBE_MARKER": str(marker)},
        check=True,
    )
    assert "Not running." in result.stdout
    assert not marker.exists()
