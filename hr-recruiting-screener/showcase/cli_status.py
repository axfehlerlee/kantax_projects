import json
import subprocess


def cli_ready(name):
    command = ["claude", "auth", "status"] if name == "claude" else ["codex", "login", "status"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=12)
        if name == "claude":
            return result.returncode == 0 and json.loads(result.stdout).get("loggedIn") is True
        return result.returncode == 0
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return False
