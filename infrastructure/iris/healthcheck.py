
import json
import sys
from urllib.request import Request, urlopen

URL = "http://127.0.0.1:52773/fhir/r4/metadata"

try:
    request = Request(
        URL,
        method="GET",
        headers={
            "Accept": "application/fhir+json",
        },
    )

    with urlopen(request, timeout=5) as response:
        capability = json.load(response)

        if (
            response.status == 200
            and capability.get("resourceType") == "CapabilityStatement"
            and capability.get("fhirVersion") == "4.0.1"
        ):
            print("FHIR R4 endpoint is healthy")
            sys.exit(0)

        print("Unexpected FHIR CapabilityStatement")
        sys.exit(1)

except Exception as exc:
    print(f"FHIR healthcheck failed: {exc}")
    sys.exit(1)
