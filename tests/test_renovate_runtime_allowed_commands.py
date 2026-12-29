from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_CONFIG = ROOT / "automation" / "renovate" / "runtime-config.cjs"


def _runtime_command_matches(commands: list[str]) -> dict[str, object]:
    script = (
        "const config = require(process.argv[1]); "
        "const commands = process.argv.slice(2); "
        "const matches = commands.map((command) => "
        "config.allowedCommands.some((pattern) => new RegExp(pattern).test(command))); "
        "process.stdout.write(JSON.stringify({allowedCommands: config.allowedCommands, matches}));"
    )
    completed = subprocess.run(
        ["node", "-e", script, str(RUNTIME_CONFIG), *commands],
        check=True,
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    return json.loads(completed.stdout)


def test_runtime_allows_only_exact_repoground_post_upgrade_commands() -> None:
    commands = [
        "bash /home/alex/.local/share/renovate-fleet/current/automation/renovate/repoground-lock-coupling.sh",
        "bash /home/alex/.local/share/renovate-fleet/current/automation/renovate/repoground-workflow-refresh.sh",
        "python3 scripts/ci/refresh_workflow_control_plane.py",
        "bash /home/alex/.local/share/renovate-fleet/current/automation/renovate/repoground-workflow-refresh.sh --root .",
        "bash automation/renovate/repoground-workflow-refresh.sh",
        "bash -lc '/home/alex/.local/share/renovate-fleet/current/automation/renovate/repoground-workflow-refresh.sh'",
    ]

    resolved = _runtime_command_matches(commands)

    assert resolved["allowedCommands"] == [
        r"^bash /home/alex/\.local/share/renovate-fleet/current/automation/renovate/repoground-lock-coupling\.sh$",
        r"^bash /home/alex/\.local/share/renovate-fleet/current/automation/renovate/repoground-workflow-refresh\.sh$",
    ]
    assert resolved["matches"] == [True, True, False, False, False, False]



def _runtime_custom_env() -> dict[str, str]:
    script = (
        "const config = require(process.argv[1]); "
        "process.stdout.write(JSON.stringify(config.customEnvVariables ?? null));"
    )
    completed = subprocess.run(
        ["node", "-e", script, str(RUNTIME_CONFIG)],
        check=True,
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    return json.loads(completed.stdout)


def _renovate_auth_env(parent: dict[str, str], count: int) -> dict[str, str]:
    """Renovate 42.99.0 lib/util/git/auth.ts: append auth from the inherited count."""
    env: dict[str, str] = {}
    index = int(parent.get("GIT_CONFIG_COUNT", "0"))
    for _ in range(count):
        env[f"GIT_CONFIG_KEY_{index}"] = f"url.https://x-access-token:t{index}@github.com/.insteadOf"
        env[f"GIT_CONFIG_VALUE_{index}"] = "https://github.com/"
        index += 1
    env["GIT_CONFIG_COUNT"] = str(index)
    return env


def _renovate_post_upgrade_env(parent: dict[str, str], custom: dict[str, str]) -> dict[str, str]:
    """Renovate 42.99.0 lib/util/exec/utils.ts getChildEnv with extraEnv = git auth env.

    Parent values are copied only for the basic allowlist plus the extraEnv keys,
    and the merge order is extraEnv, parentEnv, customEnvVariables.
    """
    extra = _renovate_auth_env(parent, count=1)
    allowed = {"HOME", "PATH", "LANG", "LC_ALL", *extra}
    parent_env = {key: value for key, value in parent.items() if key in allowed}
    return {**extra, **parent_env, **custom}


def _runner_parent_env(tmp_path: Path) -> dict[str, str]:
    """Environment run-fleet.sh hands to Renovate, started from a host with its own hooks."""
    script = (
        "set -euo pipefail\n"
        "eval \"$(sed -n '/^# Use GIT_CONFIG_PARAMETERS/,/^export GIT_CONFIG_PARAMETERS=/p' \"$1\")\"\n"
        "env -0\n"
    )
    host = {
        "HOME": str(tmp_path),
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.hooksPath",
        "GIT_CONFIG_VALUE_0": str(tmp_path / "host-hooks"),
    }
    completed = subprocess.run(
        ["bash", "-c", script, "bash", str(ROOT / "automation" / "renovate" / "run-fleet.sh")],
        check=True,
        env=host,
        capture_output=True,
    )
    pairs = [item.split(b"=", 1) for item in completed.stdout.split(b"\0") if b"=" in item]
    return {key.decode(): value.decode() for key, value in pairs}


def test_post_upgrade_git_keeps_hook_override_and_renovate_auth(tmp_path: Path) -> None:
    parent = _runner_parent_env(tmp_path)
    assert "GIT_CONFIG_COUNT" not in parent
    assert "GIT_CONFIG_KEY_0" not in parent

    child = _renovate_post_upgrade_env(parent, _runtime_custom_env())
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=child)

    hooks = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"],
        check=True, cwd=repo, env=child, text=True, capture_output=True,
    )
    assert hooks.stdout == "/dev/null\n"
    url = subprocess.run(
        ["git", "ls-remote", "--get-url", "https://github.com/heimgewebe/repoground.git"],
        check=True, cwd=repo, env=child, text=True, capture_output=True,
    )
    assert url.stdout == "https://x-access-token:t0@github.com/heimgewebe/repoground.git\n"
