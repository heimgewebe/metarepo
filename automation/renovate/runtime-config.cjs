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
  // Renovate forwards only allowlisted parent variables to post-upgrade
  // commands. Keep the runner's hook override (run-fleet.sh) for them too.
  customEnvVariables: {
    GIT_CONFIG_PARAMETERS: "'core.hooksPath=/dev/null'",
  },
  allowedCommands: [
    "^bash /home/alex/\\.local/share/renovate-fleet/current/automation/renovate/repoground-lock-coupling\\.sh$",
    "^bash /home/alex/\\.local/share/renovate-fleet/current/automation/renovate/repoground-workflow-refresh\\.sh$",
  ],
};
