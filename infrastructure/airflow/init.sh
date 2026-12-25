#!/usr/bin/env bash

set -euo pipefail

CONNECTIONS_FILE="/opt/airflow/project/config/connections.json"

echo "[INIT] Starting Airflow initialization"

echo "[INIT] Migrating metadata database"
airflow db migrate

echo "[INIT] Checking connections configuration"

if [[ ! -f "$CONNECTIONS_FILE" ]]; then
    echo "[ERROR] Connections file not found: $CONNECTIONS_FILE"
    exit 1
fi

echo "[INIT] Importing connections"

airflow connections import \
    --overwrite \
    "$CONNECTIONS_FILE"

echo "[INIT] Registered connections"

airflow connections list

echo "[INIT] Airflow initialization completed"