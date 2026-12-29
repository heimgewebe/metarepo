#!/usr/bin/env bash
set -euo pipefail

RENOVATE_VERSION="42.99.0"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="${SCRIPT_DIR}/runtime-config.cjs"
SYSTEM_TOOL_PATH="/usr/local/bin:/usr/bin:/bin"
DEFAULT_NPX_BIN="/usr/bin/npx"
# NixOS system packages are exposed through the active system profile.
if [[ -d /run/current-system/sw/bin ]]; then
  SYSTEM_TOOL_PATH="/run/current-system/sw/bin:${SYSTEM_TOOL_PATH}"
  DEFAULT_NPX_BIN="/run/current-system/sw/bin/npx"
fi
NPX_BIN="${RENOVATE_NPX_BIN:-${DEFAULT_NPX_BIN}}"
DEFAULT_TOOL_PATH="${HOME}/.cargo/bin:${HOME}/.local/bin:${HOME}/.bun/bin:${SYSTEM_TOOL_PATH}"
export PATH="${RENOVATE_TOOL_PATH:-${DEFAULT_TOOL_PATH}}"

RUNTIME_DIR="${RENOVATE_XDG_RUNTIME_DIR:-${XDG_RUNTIME_DIR:-/run/user/$(id -u)}}"
if [[ -d "${RUNTIME_DIR}" ]]; then
  export XDG_RUNTIME_DIR="${RUNTIME_DIR}"
  export DBUS_SESSION_BUS_ADDRESS="unix:path=${RUNTIME_DIR}/bus"
fi

# Renovate runs in fresh clones. Host-wide hooks are workstation policy for
# interactive checkouts and must not interfere with the bot's own branch
# lifecycle, especially remote branch cleanup.
# Use GIT_CONFIG_PARAMETERS instead of numbered GIT_CONFIG_COUNT entries:
# Renovate appends its own git auth entries starting at an inherited
# GIT_CONFIG_COUNT, and when it builds post-upgrade command environments the
# inherited count overrides its generated one, hiding the auth entries. Drop
# any inherited numbered entries so Renovate's auth starts at index 0.
while IFS= read -r git_config_var; do
  unset "${git_config_var}"
done < <(compgen -e | grep -E '^GIT_CONFIG_(COUNT|KEY_[0-9]+|VALUE_[0-9]+)$' || true)
unset git_config_var
export GIT_CONFIG_PARAMETERS="'core.hooksPath=/dev/null'"

[[ "${NPX_BIN}" == /* && -x "${NPX_BIN}" ]] || {
  echo "RENOVATE_NPX_BIN must name an executable absolute path: ${NPX_BIN}" >&2
  exit 2
}
command -v gh > /dev/null 2>&1 || {
  echo "gh is required" >&2
  exit 2
}
[[ -f "${CONFIG_FILE}" ]] || {
  echo "Renovate runtime config missing: ${CONFIG_FILE}" >&2
  exit 2
}

TOKEN="$(gh auth token)"
[[ -n "${TOKEN}" ]] || {
  echo "gh auth token returned an empty token" >&2
  exit 2
}

export RENOVATE_TOKEN="${TOKEN}"
export RENOVATE_CONFIG_FILE="${CONFIG_FILE}"
unset TOKEN

exec "${NPX_BIN}" --yes "renovate@${RENOVATE_VERSION}" "$@"
