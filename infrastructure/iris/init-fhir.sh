
#!/bin/sh

set -eu

INIT_SCRIPT="/init/init-fhir.script"
READY_FILE="/tmp/fhir-ready"
LOG_FILE="/tmp/fhir-init.log"

rm -f "${READY_FILE}"

echo "[FHIR INIT] Running ObjectScript installer"

if ! iris session IRIS -U HSLIB \
    < "${INIT_SCRIPT}" \
    > "${LOG_FILE}" 2>&1
then
    cat "${LOG_FILE}"
    echo "[FHIR INIT] ObjectScript session failed"
    exit 1
fi

cat "${LOG_FILE}"

if grep -q "FHIR_INIT_FAILED" "${LOG_FILE}"; then
    echo "[FHIR INIT] Installation failed"
    exit 1
fi

if ! grep -q '^FHIR_INIT_SUCCESS[[:space:]]*$' "${LOG_FILE}"; then
    echo "[FHIR INIT] Success marker not found"
    exit 1
fi

touch "${READY_FILE}"

echo "[FHIR INIT] Initialization completed"
