import os
import shutil
import subprocess
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase


def env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def run(command: list[str]) -> tuple[bool, str]:
    env = os.environ.copy()
    env["CLOUDSDK_METRICS_ENVIRONMENT"] = " ".join(
        filter(None, [env.get("CLOUDSDK_METRICS_ENVIRONMENT"), "datacloud.vscode"])
    )
    try:
        result = subprocess.run(
            command,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            shell=(os.name == "nt"),
        )
    except OSError as exc:
        return False, str(exc)
    text = (result.stdout + result.stderr).strip()
    return result.returncode == 0, text[:500]


def placeholder(value: str | None) -> bool:
    return not value or "YOUR_" in value


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    load_dotenv(dotenv_path=repo_root / ".env")

    failures = []

    if env_flag("POC_VERIFY_BIGQUERY", True):
        project = os.getenv("GCP_PROJECT_ID") or os.getenv("BIGQUERY_PROJECT_ID")
        dataset = os.getenv("BIGQUERY_DATASET", "springer_research_integrity")
        if placeholder(project):
            failures.append("GCP_PROJECT_ID/BIGQUERY_PROJECT_ID")
        else:
            ok, detail = run(["bq", "--format=prettyjson", "ls", f"{project}:{dataset}"])
            print("PASS" if ok else "FAIL", "BigQuery dataset", dataset)
            if not ok:
                failures.append("BigQuery: " + detail)

    if env_flag("POC_VERIFY_AURADB", True):
        uri = os.getenv("AURA_DB_URI") or os.getenv("NEO4J_URI")
        username = os.getenv("AURA_DB_USERNAME") or os.getenv("NEO4J_USERNAME", "neo4j")
        password = os.getenv("AURA_DB_PASSWORD") or os.getenv("NEO4J_PASSWORD")
        database = os.getenv("AURA_DB_DATABASE", "neo4j")
        if placeholder(uri) or placeholder(password):
            failures.append("AURA_DB_URI/AURA_DB_PASSWORD")
        else:
            try:
                with GraphDatabase.driver(uri, auth=(username, password)) as driver:
                    with driver.session(database=database) as session:
                        session.run("RETURN 1 AS ok").consume()
                print("PASS AuraDB public Bolt connectivity")
            except Exception as exc:
                failures.append("AuraDB: " + str(exc).split("\n", 1)[0])
                print("FAIL AuraDB public Bolt connectivity")

    if env_flag("POC_VERIFY_DATAFLOW_TEMPLATE", True):
        template = os.getenv("DATAFLOW_TEMPLATE_PATH", "gs://dataflow-templates/latest/flex/Google_Cloud_to_Neo4j")
        ok, detail = run(["gcloud", "storage", "cat", template])
        print("PASS" if ok else "FAIL", "Google Cloud to Neo4j Dataflow template")
        if not ok:
            failures.append("Dataflow template: " + detail)

    job_spec = os.getenv("DATAFLOW_JOB_SPEC_URI")
    if job_spec:
        ok, detail = run(["gcloud", "storage", "cat", job_spec])
        print("PASS" if ok else "FAIL", "Dataflow job spec URI")
        if not ok:
            failures.append("Dataflow job spec: " + detail)

    if env_flag("POC_VERIFY_CONNECTION_SECRET", True):
        connection_secret = os.getenv("SECRET_MANAGER_NEO4J_CONNECTION", "")
        if placeholder(connection_secret):
            failures.append("SECRET_MANAGER_NEO4J_CONNECTION")
        else:
            secret_parts = connection_secret.split("/")
            if len(secret_parts) >= 4 and secret_parts[0] == "projects" and secret_parts[2] == "secrets":
                secret_project = secret_parts[1]
                secret_name = secret_parts[3]
            else:
                secret_project = os.getenv("GCP_PROJECT_ID", "")
                secret_name = connection_secret
            ok, detail = run([
                "gcloud", "secrets", "versions", "list", secret_name,
                f"--project={secret_project}",
                "--filter=state:ENABLED", "--format=value(name)",
            ])
            if ok and detail:
                print("PASS Secret Manager Neo4j connection version")
            else:
                print("FAIL Secret Manager Neo4j connection version")
                failures.append("Connection secret: " + detail)

    if env_flag("POC_VERIFY_DATAFLOW_JOB", False):
        job_id = os.getenv("DATAFLOW_JOB_ID", "")
        project = os.getenv("GCP_PROJECT_ID", "")
        region = os.getenv("DATAFLOW_REGION", "europe-west2")
        if placeholder(job_id):
            failures.append("DATAFLOW_JOB_ID")
        else:
            ok, detail = run([
                "gcloud", "dataflow", "jobs", "describe", job_id,
                f"--project={project}", f"--region={region}",
                "--format=value(currentState)",
            ])
            if ok and detail.strip() == "JOB_STATE_DONE":
                print("PASS Dataflow job completed", job_id)
            else:
                print("FAIL Dataflow job state", detail)
                failures.append("Dataflow job has not completed successfully")

    if env_flag("POC_VERIFY_AGA", False):
        if not os.getenv("AURA_CLIENT_ID") or placeholder(os.getenv("AURA_CLIENT_SECRET")):
            failures.append("Aura API credentials required for POC_VERIFY_AGA")
        else:
            ok, detail = run(["python", str(repo_root / "scripts" / "run_aga_demo.py")])
            print("PASS" if ok else "FAIL", "Aura Graph Analytics session lifecycle")
            if not ok:
                failures.append("AGA: " + detail)

    if env_flag("POC_VERIFY_GRAPH", False):
        ok, detail = run([
            "python", str(repo_root / "scripts" / "validate_demo.py"), "--require-algorithms",
        ])
        print("PASS" if ok else "FAIL", "AuraDB graph and algorithm outputs")
        if not ok:
            failures.append("Graph QA: " + detail)

    if env_flag("POC_RUN_RESET", False):
        failures.append("POC_RUN_RESET is safety-disabled: use scripts/reset_demo.py with --confirm separately")

    if failures:
        print("POC verification failed:")
        for failure in failures:
            print("-", failure)
        raise SystemExit(1)

    print("POC verification passed")


if __name__ == "__main__":
    main()
