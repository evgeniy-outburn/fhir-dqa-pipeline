
#!/bin/bash

set -euo pipefail

CONNECTIONS_FILE="/opt/airflow/project/config/connections.json"

echo "[AIRFLOW INIT] Migrating database"

airflow db migrate

echo "[AIRFLOW INIT] Importing connections"

if [ ! -f "${CONNECTIONS_FILE}" ]; then
    echo "Connections file not found"
    exit 1
fi

airflow connections import --overwrite "${CONNECTIONS_FILE}"

echo "[AIRFLOW INIT] Configuring IRIS credentials"

python - <<'PY'
import os

from airflow.models import Connection
from airflow.utils.session import create_session

with create_session() as session:
    connection = (
        session.query(Connection)
        .filter(Connection.conn_id == "iris_fhir_api")
        .one()
    )

    connection.login = os.environ["IRIS_FHIR_USERNAME"]
    connection.password = os.environ["IRIS_FHIR_PASSWORD"]

    session.flush()

print("IRIS connection credentials configured")
PY

echo "[AIRFLOW INIT] Initialization completed"
