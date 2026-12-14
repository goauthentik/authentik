#!/usr/bin/env bash
# Test the server image without changing it, test-only files are mounted.
set -e -x -o pipefail
hash="$(git rev-parse HEAD || openssl rand -base64 36 | sha256sum)"

AUTHENTIK_IMAGE="${AUTHENTIK_IMAGE:-authentik.invalid/goauthentik/server}"
AUTHENTIK_TAG="${AUTHENTIK_TAG:-$(echo "$hash" | cut -c1-15)}"

if [ -f lifecycle/container/.env ]; then
    echo "Existing .env file, aborting"
    exit 1
fi

echo PG_PASS="$(openssl rand -base64 36 | tr -d '\n')" >lifecycle/container/.env
echo AUTHENTIK_SECRET_KEY="$(openssl rand -base64 60 | tr -d '\n')" >>lifecycle/container/.env
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-authentik-test-${AUTHENTIK_TAG}}"
if [ "${CI:-}" = "true" ]; then
    export COMPOSE_FILE="lifecycle/container/compose.yml:tests/container/compose.ci.yml"
else
    export COMPOSE_FILE=lifecycle/container/compose.yml
fi

if [[ -v BUILD ]]; then
    echo AUTHENTIK_IMAGE="${AUTHENTIK_IMAGE}" >>lifecycle/container/.env
    echo AUTHENTIK_TAG="${AUTHENTIK_TAG}" >>lifecycle/container/.env

    # Ensure buildx is installed
    docker buildx install
    touch lifecycle/container/.env

    docker build -t "${AUTHENTIK_IMAGE}:${AUTHENTIK_TAG}" -f lifecycle/container/Dockerfile .
fi

kit="$(mktemp -d)"
# mktemp creates it 0700, but the image reads it as uid 1000
chmod 755 "$kit"
if [ -n "${AUTHENTIK_TEST_KIT_TAR:-}" ] && [ -f "${AUTHENTIK_TEST_KIT_TAR}" ]; then
    tar -xf "${AUTHENTIK_TEST_KIT_TAR}" -C "$kit"
else
    # A tar stream, as the local exporter can hang, https://github.com/moby/buildkit/issues/4453
    docker buildx build --target test-kit --output type=tar,dest=- -f lifecycle/container/Dockerfile . |
        tar -x -C "$kit"
fi

# Check that shipped code doesn't import a package only the test kit provides, because it would
# pass the tests and fail in production. All shards would find the same, so the first one checks
if [ "${CI_RUN_ID:-1}" = 1 ]; then
    docker compose run --rm --no-deps -v "${kit}:/test-kit:ro" \
        --entrypoint /ak-root/.venv/bin/python server /test-kit/check_dev_imports.py
fi

# The distroless image doesn't ship the tests, so they're mounted too
docker compose run --rm \
    -v "${kit}:/test-kit:ro" \
    -v "${PWD}/tests:/tests:ro" \
    -e PYTEST_ADDOPTS=--junitxml=/dev/shm/unittest.xml \
    -e PYTHONPATH=/test-kit/sc \
    -e CI -e CI_RUN_ID -e CI_TOTAL_RUNS -e CI_TEST_SEED -e CI_PYTEST_WORKERS -e GITHUB_ACTIONS \
    -e AUTHENTIK_COMPLIANCE__FIPS__ENABLED \
    server test-all
docker compose down -v
