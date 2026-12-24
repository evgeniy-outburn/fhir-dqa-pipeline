import base64
import subprocess
import sys

if __name__ == "__main__":
    subprocess.run(
        ["airflow", "dags", "trigger", "fhir_test_data_pipeline", "--conf",
         base64.b64decode(sys.argv[1]).decode()], check=True
    )
