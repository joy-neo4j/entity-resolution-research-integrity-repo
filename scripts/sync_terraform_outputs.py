import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from dotenv import load_dotenv


def terraform_path() -> str:
    configured = os.getenv("TERRAFORM_BIN")
    if configured:
        return configured
    found = shutil.which("terraform")
    if found:
        return found
    winget = (
        Path.home()
        / "AppData/Local/Microsoft/WinGet/Packages/Hashicorp.Terraform_Microsoft.Winget.Source_8wekyb3d8bbwe/terraform.exe"
    )
    if winget.exists():
        return str(winget)
    raise RuntimeError("Terraform executable not found")


def cli(
    command: list[str],
    *,
    capture: bool = False,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["CLOUDSDK_METRICS_ENVIRONMENT"] = " ".join(
        filter(None, [env.get("CLOUDSDK_METRICS_ENVIRONMENT"), "datacloud.vscode"])
    )
    try:
        return subprocess.run(
            command,
            env=env,
            cwd=str(cwd) if cwd else None,
            check=False,
            capture_output=capture,
            text=True,
            shell=(os.name == "nt" and command[0] == "gcloud"),
        )
    except OSError as exc:
        raise RuntimeError(f"Could not start {command[0]}: {exc}") from exc


def terraform_output(directory: Path) -> dict:
    result = cli([terraform_path(), "output", "-json"], capture=True, cwd=directory)
    if result.returncode:
        raise RuntimeError("Terraform outputs unavailable. Apply infrastructure first.")
    data = json.loads(result.stdout)
    return {name: item.get("value") for name, item in data.items()}


def secret_version(secret_id: str, value: str) -> None:
    if not secret_id or not value:
        raise RuntimeError("Secret ID or value is missing")
    secret_id = secret_id.split("/versions/", 1)[0]
    secret_name = secret_id.rsplit("/", 1)[-1]
    secret_project = secret_id.split("/")[1] if secret_id.startswith("projects/") else os.getenv("GCP_PROJECT_ID", "")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(value)
            temp_file.flush()
        try:
            temp_path.chmod(0o600)
        except OSError:
            pass
        result = cli([
            "gcloud", "secrets", "versions", "add", secret_name,
            f"--project={secret_project}", f"--data-file={temp_path}",
        ], capture=True)
        if result.returncode:
            raise RuntimeError(f"Failed to write Secret Manager value for {secret_id}")
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def update_env_file(path: Path, values: dict[str, str]) -> None:
    original = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    updated = []
    written = set()
    for line in original:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0]
            if key in values:
                updated.append(f"{key}={values[key]}")
                written.add(key)
                continue
        updated.append(line)
    for key, value in values.items():
        if key not in written:
            updated.append(f"{key}={value}")
    path.write_text("\n".join(updated) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Terraform outputs to local .env and Secret Manager")
    parser.add_argument("--env-file", default=".env")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    env_path = repo_root / args.env_file
    load_dotenv(dotenv_path=env_path, override=True)

    outputs = terraform_output(repo_root / "terraform")
    required = [
        "auradb_connection_url",
        "auradb_username",
        "auradb_initial_password",
        "auradb_password_secret_id",
        "aura_client_secret_id",
        "neo4j_connection_secret_id",
        "dataflow_service_account",
        "dataflow_staging_bucket",
    ]
    missing = [name for name in required if not outputs.get(name)]
    if missing:
        raise RuntimeError(f"Required Terraform outputs missing: {', '.join(missing)}")

    client_secret = os.getenv("AURA_CLIENT_SECRET", "")
    if not client_secret or "YOUR_" in client_secret:
        raise RuntimeError("Set a valid AURA_CLIENT_SECRET in .env before syncing outputs")

    secret_version(outputs["auradb_password_secret_id"], outputs["auradb_initial_password"])
    secret_version(outputs["aura_client_secret_id"], client_secret)

    bucket_uri = outputs["dataflow_staging_bucket"].rstrip("/")
    project_id = os.getenv("GCP_PROJECT_ID", "")
    secret_connection_id = outputs["neo4j_connection_secret_id"]
    config_uri = f"{bucket_uri}/config/springer"

    env_updates = {
        "AURA_DB_URI": outputs["auradb_connection_url"],
        "AURA_DB_USERNAME": outputs["auradb_username"],
        "AURA_DB_PASSWORD": outputs["auradb_initial_password"],
        "AURA_DB_DATABASE": os.getenv("AURA_DB_DATABASE", "neo4j"),
        "AURA_DB_TIER": "professional",
        "AURA_DB_MEMORY_GB": "4",
        "AURA_DB_STORAGE_GB": "8",
        "AURA_DB_REGION": os.getenv("GCP_REGION", "europe-west2"),
        "NEO4J_URI": outputs["auradb_connection_url"],
        "NEO4J_USER": outputs["auradb_username"],
        "NEO4J_USERNAME": outputs["auradb_username"],
        "NEO4J_PASSWORD": outputs["auradb_initial_password"],
        "NEO4J_DATABASE": os.getenv("AURA_DB_DATABASE", "neo4j"),
        "DATAFLOW_SERVICE_ACCOUNT": outputs["dataflow_service_account"],
        "DATAFLOW_SUBNETWORK": "regions/europe-west2/subnetworks/default",
        "DATAFLOW_JOB_ID": "",
        "GCS_DATAFLOW_STAGING_URI": f"{bucket_uri}/staging",
        "GCS_DATAFLOW_TEMP_URI": f"{bucket_uri}/temp",
        "GCS_DATAFLOW_TEMPLATE_CONFIG_URI": config_uri,
        "DATAFLOW_JOB_SPEC_URI": f"{config_uri}/job-spec.json",
        "DATAFLOW_NEO4J_CONNECTION_SECRET_ID": f"{secret_connection_id}/versions/latest",
        "SECRET_MANAGER_AURA_DB_PASSWORD": outputs["auradb_password_secret_id"],
        "SECRET_MANAGER_AURA_CLIENT_SECRET": outputs["aura_client_secret_id"],
        "SECRET_MANAGER_NEO4J_CONNECTION": secret_connection_id,
        "GCP_PROJECT_ID": project_id,
        "BIGQUERY_PROJECT_ID": os.getenv("BIGQUERY_PROJECT_ID") or project_id,
    }
    update_env_file(env_path, env_updates)
    print("Synced AuraDB connection, service accounts, bucket paths, and Secret Manager versions to .env.")
    print("Secret values were not printed. Protect the local .env and Terraform state; rotate POC credentials after use.")


if __name__ == "__main__":
    main()
