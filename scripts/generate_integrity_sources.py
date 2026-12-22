#!/usr/bin/env python3
"""
Generate the canonical list of integrity sources (Pull-Model).

Source of truth:
  - fleet/repos.yml (Fleet membership)
  - fleet/repo-metadata.yml (Metadata, overrides)

Compatibility fallback:
  - repos.yml is read only when the canonical metadata file is absent.

Output:
  - reports/integrity/sources.v1.json by default
  - an alternate path with --output for read-only drift validation
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure the repository root is in the path for wgx imports
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# Import must follow the repository-root path bootstrap above.
from wgx import repo_config  # noqa: E402

DEFAULT_OUTPUT = Path("reports/integrity/sources.v1.json")


def load_yaml(yaml_mod: Any, path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return yaml_mod.safe_load(f)


def utc_now_iso() -> str:
    # Support SOURCE_DATE_EPOCH for reproducible builds
    if "SOURCE_DATE_EPOCH" in os.environ:
        ts = int(os.environ["SOURCE_DATE_EPOCH"])
        return (
            datetime.fromtimestamp(ts, timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def detect_repo_root() -> Path:
    env = os.environ.get("HG_ROOT") or os.environ.get("HEIMGEWEBE_ROOT")
    if env:
        return Path(env).resolve()
    return _REPO_ROOT


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate integrity source metadata.")
    parser.add_argument(
        "--output",
        type=Path,
        help=(
            "alternate output path; timestamp idempotence remains bound to the "
            f"canonical {DEFAULT_OUTPUT} report"
        ),
    )
    return parser.parse_args(argv)


def selected_output(repo_root: Path, override: Path | None) -> Path:
    if override is None:
        return repo_root / DEFAULT_OUTPUT
    if override.is_absolute():
        return override
    return repo_root / override


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    try:
        import yaml
    except ModuleNotFoundError:
        # Metarepo tooling requires PyYAML via uv.
        sys.exit(
            "Error: pyyaml not installed. Please run via "
            "'uv run scripts/generate_integrity_sources.py'."
        )

    repo_root = detect_repo_root()
    fleet_repos_file = repo_root / "fleet/repos.yml"
    metadata_file = repo_root / "fleet/repo-metadata.yml"
    legacy_repos_yml_file = repo_root / "repos.yml"
    canonical_output_file = repo_root / DEFAULT_OUTPUT
    output_file = selected_output(repo_root, args.output)

    # Load Fleet Membership
    if not fleet_repos_file.exists():
        print(f"Error: {fleet_repos_file} not found.")
        sys.exit(1)

    fleet_data = load_yaml(yaml, fleet_repos_file)

    try:
        fleet_list = repo_config.active_fleet_names(fleet_data)
    except ValueError as exc:
        sys.exit(f"Error: {exc}")

    # Load Repo Configs (for overrides/owner)
    repo_configs = {}
    default_owner = "heimgewebe"

    if metadata_file.exists():
        raw_metadata = load_yaml(yaml, metadata_file)
        if not isinstance(raw_metadata, dict):
            sys.exit(f"Error: {metadata_file} must have a mapping root.")
        if raw_metadata.get("schema_version") != 1:
            sys.exit(f"Error: {metadata_file} schema_version must be 1.")
        github = raw_metadata.get("github", {})
        if not isinstance(github, dict):
            sys.exit(f"Error: {metadata_file} github must be a mapping.")
        default_owner = github.get("owner", default_owner)
        repositories = raw_metadata.get("repositories", {})
        if not isinstance(repositories, dict):
            sys.exit(f"Error: {metadata_file} repositories must be a mapping.")
        for name, config in repositories.items():
            if isinstance(name, str) and isinstance(config, dict):
                repo_configs[name] = config
    elif legacy_repos_yml_file.exists():
        print(
            "Warning: canonical metadata missing; using compatibility projection "
            f"{legacy_repos_yml_file}",
            file=sys.stderr,
        )
        raw_repos = load_yaml(yaml, legacy_repos_yml_file)
        default_owner = raw_repos.get("github", {}).get("owner", default_owner)

        if "repos" in raw_repos and isinstance(raw_repos["repos"], list):
            for repository in raw_repos["repos"]:
                name = repository.get("name")
                if name:
                    repo_configs[name] = repository

    if not fleet_list:
        print(
            f"Warning: No repositories found in {fleet_repos_file}; "
            "generated sources list will be empty.",
            file=sys.stderr,
        )

    sources = []
    seen_repos = set()

    for repo_name in sorted(fleet_list):
        config = repo_configs.get(repo_name, {})
        # Metadata may explicitly disable integrity for one Fleet member. The
        # generated repos.yml is consulted only by the compatibility fallback.

        owner = default_owner
        if repo_name == "commonthing" and config.get("url") == "https://github.com/alexdermohr/commonthing":
            owner = "alexdermohr"
        full_repo_name = f"{owner}/{repo_name}"

        if full_repo_name in seen_repos:
            print(f"Error: Duplicate repo detected: {full_repo_name}", file=sys.stderr)
            sys.exit(1)
        seen_repos.add(full_repo_name)

        # Contract: https://github.com/<owner>/<repo>/releases/download/integrity/summary.json
        summary_url = (
            f"https://github.com/{owner}/{repo_name}/"
            "releases/download/integrity/summary.json"
        )

        # Fleet implies enabled unless canonical metadata explicitly disables it.
        enabled = True
        integrity_config = config.get("integrity", {})
        if (
            isinstance(integrity_config, dict)
            and integrity_config.get("enabled") is False
        ):
            enabled = False

        sources.append(
            {
                "repo": full_repo_name,
                "summary_url": summary_url,
                "enabled": enabled,
            }
        )

    # Timestamp stability is always derived from the canonical tracked report,
    # even when --output points at a temporary candidate. This lets validators
    # compare bytes without ever rewriting the tracked artifact.
    existing_data = None
    if canonical_output_file.exists():
        try:
            with open(canonical_output_file, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
        except Exception:
            pass

    new_generated_at = utc_now_iso()

    if existing_data and existing_data.get("sources") == sources:
        # Content didn't change, preserve timestamp to avoid noise.
        new_generated_at = existing_data.get("generated_at", new_generated_at)
        print(
            f"No changes detected for {canonical_output_file}, preserving timestamp."
        )
    else:
        print(
            f"Changes detected relative to {canonical_output_file}; "
            f"writing {output_file}"
        )

    output_data = {
        "apiVersion": "integrity.sources.v1",
        "generated_at": new_generated_at,
        "sources": sources,
    }

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
