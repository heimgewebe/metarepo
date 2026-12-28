from __future__ import annotations

import json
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


def test_runtime_forwards_runner_git_config_entries_to_post_upgrade_commands() -> None:
    """Renovate appends its git auth at GIT_CONFIG_COUNT; entry 0 must reach the child."""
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
    custom_env = json.loads(completed.stdout)
    runner_text = (ROOT / "automation" / "renovate" / "run-fleet.sh").read_text(encoding="utf-8")
    exported = {
        line.split("=", 1)[0].removeprefix("export "): line.split("=", 1)[1]
        for line in runner_text.splitlines()
        if line.startswith("export GIT_CONFIG_")
    }

    assert exported["GIT_CONFIG_COUNT"] == "1"
    assert custom_env == {
        "GIT_CONFIG_KEY_0": exported["GIT_CONFIG_KEY_0"],
        "GIT_CONFIG_VALUE_0": exported["GIT_CONFIG_VALUE_0"],
    }
