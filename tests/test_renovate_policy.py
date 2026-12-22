from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "fleet" / "renovate_policy.py"
SPEC = importlib.util.spec_from_file_location("renovate_policy", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
renovate_policy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renovate_policy)


def _inputs():
    fleet = renovate_policy._load_yaml(ROOT / "fleet/repos.yml", label="fleet")
    policy = renovate_policy._load_yaml(
        ROOT / "automation/renovate/dependency-updates.v1.yml", label="policy"
    )
    preset = renovate_policy._load_json(
        ROOT / "automation/renovate/default.json", label="preset"
    )
    return fleet, policy, preset


def test_current_policy_preset_baseline_and_projection_are_valid() -> None:
    projection, summary = renovate_policy.validate_all()
    assert summary == {"active_fleet_count": 11, "explicit_rollout_count": 4}
    assert projection["runtime_mode"] == "self-hosted-heim-pc"
    assert projection["credential_source"] == "gh-auth-token-transient"
    assert projection["expected_hosted_app_repositories"] == []
    assert projection["prepared_repositories"] == []
    assert len(projection["expected_renovate_repositories"]) == 11
    assert set(projection["expected_renovate_repositories"]) == {
        "alexdermohr/commonthing",
        "heimgewebe/metarepo",
        "heimgewebe/wgx",
        "heimgewebe/contracts-mirror",
        "heimgewebe/audio",
        "heimgewebe/chronik",
        "heimgewebe/repoground",
        "heimgewebe/schauwerk",
        "heimgewebe/grabowski",
        "heimgewebe/konvergenzregelkreis",
        "heimgewebe/heim-pc",
    }
    committed = json.loads(
        (ROOT / "automation/renovate/expected-scope.v1.json").read_text(encoding="utf-8")
    )
    assert committed == projection


def test_archived_or_non_fleet_repository_is_rejected() -> None:
    fleet, policy, _ = _inputs()
    mutated = copy.deepcopy(policy)
    mutated["rollout"]["waves"][0]["repositories"][0]["name"] = "heimlern"
    with pytest.raises(renovate_policy.PolicyError, match="not active Fleet scope"):
        renovate_policy.validate_policy(
            mutated,
            active_fleet=renovate_policy.active_fleet_repositories(fleet),
        )


def test_repository_cannot_appear_in_multiple_waves() -> None:
    fleet, policy, _ = _inputs()
    mutated = copy.deepcopy(policy)
    mutated["rollout"]["waves"][0]["repositories"].append(
        {
            "name": "audio",
            "dependabot_version_updates": "disabled",
            "renovate_version_updates": "enabled",
        }
    )
    with pytest.raises(renovate_policy.PolicyError, match="more than one wave"):
        renovate_policy.validate_policy(
            mutated,
            active_fleet=renovate_policy.active_fleet_repositories(fleet),
        )


def test_two_active_version_update_producers_fail_closed() -> None:
    fleet, policy, _ = _inputs()
    mutated = copy.deepcopy(policy)
    repo = mutated["rollout"]["waves"][0]["repositories"][1]
    repo["dependabot_version_updates"] = "enabled"
    repo["renovate_version_updates"] = "enabled"
    with pytest.raises(renovate_policy.PolicyError, match="duplicate active"):
        renovate_policy.validate_policy(
            mutated,
            active_fleet=renovate_policy.active_fleet_repositories(fleet),
        )


def test_shared_preset_groups_only_github_actions_non_major_updates() -> None:
    _, _, preset = _inputs()
    grouped = [rule for rule in preset["packageRules"] if "groupName" in rule]
    assert len(grouped) == 1
    assert grouped[0]["matchManagers"] == ["github-actions"]
    assert grouped[0]["matchUpdateTypes"] == ["minor", "patch"]


def test_shared_preset_keeps_governed_dependency_lanes_out_of_generic_renovate() -> None:
    _, _, preset = _inputs()
    rules = preset["packageRules"]
    expected = (
        {"matchUpdateTypes": ["major"], "enabled": False},
        {"matchManagers": ["github-actions"], "matchDepNames": ["python"], "enabled": False},
        {
            "matchManagers": ["github-actions"],
            "matchPackageNames": ["heimgewebe/metarepo"],
            "enabled": False,
        },
        {
            "matchManagers": ["github-actions"],
            "matchRepositories": ["heimgewebe/wgx"],
            "enabled": False,
        },
        {
            "matchManagers": ["github-actions"],
            "matchRepositories": ["alexdermohr/commonthing"],
            "enabled": False,
        },
        {
            "matchManagers": ["dockerfile", "docker-compose"],
            "matchRepositories": ["alexdermohr/commonthing"],
            "matchFileNames": ["apps/**/Dockerfile", "infra/compose/**"],
            "enabled": False,
        },
    )
    for required in expected:
        assert any(all(rule.get(key) == value for key, value in required.items()) for rule in rules)


def test_preset_cannot_enable_automerge() -> None:
    _, _, preset = _inputs()
    mutated = copy.deepcopy(preset)
    mutated["automerge"] = True
    with pytest.raises(renovate_policy.PolicyError, match="automerge=false"):
        renovate_policy.validate_preset(mutated)


def test_shared_preset_requires_exact_weekly_normal_update_schedule() -> None:
    _, _, preset = _inputs()
    assert preset["timezone"] == "Europe/Berlin"
    assert preset["schedule"] == ["* 0-3 * * 1"]
    assert preset["updateNotScheduled"] is False

    missing_schedule = copy.deepcopy(preset)
    missing_schedule.pop("schedule")
    with pytest.raises(renovate_policy.PolicyError, match="missing required fields: schedule"):
        renovate_policy.validate_preset(missing_schedule)

    widened_schedule = copy.deepcopy(preset)
    widened_schedule["schedule"] = ["* 0-4 * * 1"]
    with pytest.raises(renovate_policy.PolicyError, match="exact Monday 00:00-03:59"):
        renovate_policy.validate_preset(widened_schedule)

    additional_window = copy.deepcopy(preset)
    additional_window["schedule"].append("* 0-3 * * 2")
    with pytest.raises(renovate_policy.PolicyError, match="exact Monday 00:00-03:59"):
        renovate_policy.validate_preset(additional_window)

    wrong_timezone = copy.deepcopy(preset)
    wrong_timezone["timezone"] = "UTC"
    with pytest.raises(renovate_policy.PolicyError, match="timezone=Europe/Berlin"):
        renovate_policy.validate_preset(wrong_timezone)

    missing_update_guard = copy.deepcopy(preset)
    missing_update_guard.pop("updateNotScheduled")
    with pytest.raises(
        renovate_policy.PolicyError,
        match="missing required fields: updateNotScheduled",
    ):
        renovate_policy.validate_preset(missing_update_guard)

    updates_outside_schedule = copy.deepcopy(preset)
    updates_outside_schedule["updateNotScheduled"] = True
    with pytest.raises(
        renovate_policy.PolicyError,
        match="updateNotScheduled=false",
    ):
        renovate_policy.validate_preset(updates_outside_schedule)


def test_major_updates_cannot_be_added_to_grouped_rule() -> None:
    _, _, preset = _inputs()
    mutated = copy.deepcopy(preset)
    mutated["packageRules"][0]["matchUpdateTypes"].append("major")
    with pytest.raises(renovate_policy.PolicyError, match="major updates must remain isolated"):
        renovate_policy.validate_preset(mutated)


def test_observed_hosted_app_scope_must_match_enabled_policy_scope() -> None:
    projection, _ = renovate_policy.validate_all()
    renovate_policy.compare_observed_app_scope(projection, [])
    with pytest.raises(renovate_policy.PolicyError, match="differs"):
        renovate_policy.compare_observed_app_scope(
            projection,
            ["heimgewebe/mitschreiber"],
        )


def test_complete_fleet_copy_is_rejected_as_second_membership_list() -> None:
    fleet, policy, _ = _inputs()
    active = renovate_policy.active_fleet_repositories(fleet)
    mutated = copy.deepcopy(policy)
    explicit = {
        entry["name"]
        for wave in mutated["rollout"]["waves"]
        for entry in wave["repositories"]
    }
    mutated["rollout"]["waves"][0]["repositories"].extend(
        {
            "name": name,
            "dependabot_version_updates": "none",
            "renovate_version_updates": "disabled",
        }
        for name in sorted(active - explicit)
    )
    with pytest.raises(renovate_policy.PolicyError, match="complete active Fleet"):
        renovate_policy.validate_policy(mutated, active_fleet=active)


def test_shared_preset_disables_generic_major_updates() -> None:
    _, _, preset = _inputs()
    assert any(
        rule.get("matchUpdateTypes") == ["major"] and rule.get("enabled") is False
        for rule in preset["packageRules"]
    )


def test_shared_preset_disables_weltgewebe_deployment_image_managers() -> None:
    _, _, preset = _inputs()
    assert any(
        rule.get("matchManagers") == ["dockerfile", "docker-compose"]
        and rule.get("matchRepositories") == ["alexdermohr/commonthing"]
        and rule.get("matchFileNames") == ["apps/**/Dockerfile", "infra/compose/**"]
        and rule.get("enabled") is False
        for rule in preset["packageRules"]
    )
def test_commonthing_does_not_inherit_the_default_owner(tmp_path: Path) -> None:
    source = (ROOT / "fleet/repos.yml").read_text(encoding="utf-8")
    fleet = tmp_path / "repos.yml"
    fleet.write_text(source.replace("alexdermohr/commonthing", "other/commonthing"), encoding="utf-8")
    with pytest.raises(renovate_policy.PolicyError, match="commonthing Fleet repository identity"):
        renovate_policy.validate_all(fleet_path=fleet)
