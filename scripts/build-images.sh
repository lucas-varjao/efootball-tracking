#!/usr/bin/env bash
# Builds the app image tagged with VERSION and latest; pushes when PUSH_IMAGES=true.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER_CLI="${CONTAINER_CLI:-podman}"
PUSH_IMAGES="${PUSH_IMAGES:-false}"

# shellcheck source=../project.env
source "${ROOT_DIR}/project.env"

APP_VERSION="$(tr -d '[:space:]' < "${ROOT_DIR}/VERSION")"
if [[ ! "${APP_VERSION}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "VERSION must use MAJOR.MINOR.PATCH format, got: ${APP_VERSION}" >&2
    exit 1
fi
if [[ ! "${PUSH_IMAGES}" =~ ^(true|false)$ ]]; then
    echo "PUSH_IMAGES must be true or false, got: ${PUSH_IMAGES}" >&2
    exit 1
fi
if ! command -v "${CONTAINER_CLI}" >/dev/null 2>&1; then
    echo "Container CLI not found: ${CONTAINER_CLI}" >&2
    exit 1
fi

echo "Building ${IMAGE_REF}:${APP_VERSION} with ${CONTAINER_CLI}"
"${CONTAINER_CLI}" build \
    --build-arg APP_VERSION="${APP_VERSION}" \
    -t "${IMAGE_REF}:${APP_VERSION}" \
    -t "${IMAGE_REF}:latest" \
    "${ROOT_DIR}"

if [[ "${PUSH_IMAGES}" == "true" ]]; then
    "${CONTAINER_CLI}" push "${IMAGE_REF}:${APP_VERSION}"
    "${CONTAINER_CLI}" push "${IMAGE_REF}:latest"
fi
