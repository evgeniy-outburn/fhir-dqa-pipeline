from datetime import datetime, timezone
from pathlib import Path
import json
import hashlib

from airflow.sdk import dag, task, get_current_context


@dag(dag_id="phase01_smoke", schedule=None, start_date=datetime(2026, 1, 1, tzinfo=timezone.utc), catchup=False, tags=["dqa", "smoke"])
def smoke():
    @task
    def verify_package() -> str:
        import fhir_dqa_pipeline

        return str(fhir_dqa_pipeline.__file__)

    @task
    def write_manifest(package_path: str) -> str:
        run_id = get_current_context()["run_id"]
        run_key = hashlib.sha256(run_id.encode()).hexdigest()[:20]
        folder = Path("/data/runs") / f"smoke-{run_key}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "manifest.json"
        path.write_text(json.dumps({"run_id": run_id, "status": "success", "package": package_path}, indent=2) + "\n", encoding="utf-8")
        return str(path)

    write_manifest(verify_package())


smoke()
