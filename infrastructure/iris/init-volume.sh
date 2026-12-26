
#!/bin/bash

set -euo pipefail

DURABLE_DIR="/durable"

echo "[IRIS INIT] Preparing durable storage"

IRIS_UID="$(id -u irisowner)"
IRIS_GID="$(id -g irisowner)"

echo "[IRIS INIT] Owner UID: ${IRIS_UID}"
echo "[IRIS INIT] Owner GID: ${IRIS_GID}"

mkdir -p "${DURABLE_DIR}"

chown "${IRIS_UID}:${IRIS_GID}" "${DURABLE_DIR}"

chmod 775 "${DURABLE_DIR}"

ls -ldn "${DURABLE_DIR}"

echo "[IRIS INIT] Volume preparation completed"
