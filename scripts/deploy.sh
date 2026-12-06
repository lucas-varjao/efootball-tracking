#!/usr/bin/env bash
# Rolls the image tag in VERSION out to the homelab cluster right away, through
# homelab-gitops' scripts/deploy-image. Runs on the devbox (waitfor, gh, podman
# logged in to Docker Hub, the cluster kubeconfig).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=/dev/null
source "${ROOT_DIR}/project.env"
HOMELAB_DIR="${HOMELAB_DIR:-${HOME}/homelab-gitops}"
version="$(tr -d '[:space:]' <"${ROOT_DIR}/VERSION")"

if ! podman manifest inspect "${IMAGE_REF}:${version}" >/dev/null 2>&1; then
	sha="$(git -C "${ROOT_DIR}" rev-parse HEAD)"
	if ! git -C "${ROOT_DIR}" branch -r --contains "${sha}" | grep -q 'origin/main'; then
		echo "deploy: ${IMAGE_REF}:${version} não existe e ${sha:0:7} não está em origin/main; faça push primeiro" >&2
		exit 1
	fi
	echo "deploy: esperando o workflow de ${sha:0:7} publicar ${version}"
	waitfor --timeout 30m --every 20s \
		--until '"conclusion":"success"' \
		--fail '"conclusion":"(failure|cancelled|timed_out|startup_failure)"' \
		--pending '"status":"(queued|in_progress|waiting|pending|requested)"|^\[\]$' \
		-- gh run list -R "lucas-varjao/${APP_SLUG}" --commit "${sha}" --limit 1 --json status,conclusion
fi

exec "${HOMELAB_DIR}/scripts/deploy-image" "${APP_SLUG}" "${version}"
