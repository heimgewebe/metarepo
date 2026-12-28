const path = require("node:path");

const here = __dirname;
const preset = require(path.join(here, "default.json"));
const scope = require(path.join(here, "expected-scope.v1.json"));

if (scope.runtime_mode !== "self-hosted-heim-pc") {
  throw new Error(`unexpected Renovate runtime_mode: ${scope.runtime_mode}`);
}
if (!Array.isArray(scope.expected_renovate_repositories) || scope.expected_renovate_repositories.length === 0) {
  throw new Error("expected_renovate_repositories must be a non-empty array");
}

module.exports = {
  ...preset,
  platform: "github",
  endpoint: "https://api.github.com/",
  repositories: scope.expected_renovate_repositories,
  autodiscover: false,
  onboarding: false,
  requireConfig: "optional",
  forkProcessing: "disabled",
  platformCommit: "enabled",
  // run-fleet.sh exports GIT_CONFIG_COUNT=1 with KEY_0/VALUE_0 (core.hooksPath).
  // Renovate continues that numbering for its own git auth entries when it runs
  // post-upgrade commands, but forwards only allowlisted parent variables.
  // Without KEY_0/VALUE_0 here every git call in a post-upgrade task fails with
  // "missing config key GIT_CONFIG_KEY_0".
  customEnvVariables: {
    GIT_CONFIG_KEY_0: "core.hooksPath",
    GIT_CONFIG_VALUE_0: "/dev/null",
  },
  allowedCommands: [
    "^bash /home/alex/\\.local/share/renovate-fleet/current/automation/renovate/repoground-lock-coupling\\.sh$",
    "^bash /home/alex/\\.local/share/renovate-fleet/current/automation/renovate/repoground-workflow-refresh\\.sh$",
  ],
};
