import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from dotenv import load_dotenv


def terraform_executable() -> str:
    configured = os.getenv("TERRAFORM_BIN")
    if configured:
        return configured
    found = shutil.which("terraform")
    if found:
        return found
    winget_path = (
        Path.home()
        / "AppData/Local/Microsoft/WinGet/Packages/Hashicorp.Terraform_Microsoft.Winget.Source_8wekyb3d8bbwe/terraform.exe"
    )
    if winget_path.exists():
        return str(winget_path)
    raise RuntimeError("Terraform was not found. Install Terraform or set TERRAFORM_BIN.")


def run(
    command: list[str],
    env: dict[str, str],
    capture: bool = False,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    if command[0] == "gcloud":
        env = env.copy()
        env["CLOUDSDK_METRICS_ENVIRONMENT"] = " ".join(
            filter(None, [env.get("CLOUDSDK_METRICS_ENVIRONMENT"), "datacloud.vscode"])
        )
    return subprocess.run(
        command,
        env=env,
        cwd=str(cwd) if cwd else None,
        check=False,
        text=True,
        capture_output=capture,
        shell=(os.name == "nt" and command[0] == "gcloud"),
    )


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]

    parser = argparse.ArgumentParser(description="Run Terraform with variables loaded from the repo .env")
    parser.add_argument(
        "command",
        choices=["init", "validate", "plan", "apply", "store-db-password", "store-api-secret"],
    )
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--auto-approve", action="store_true", help="Allow Terraform apply without its interactive confirmation")
    args = parser.parse_args()

    load_dotenv(dotenv_path=repo_root / args.env_file, override=True)
    env = os.environ.copy()

    mappings = {
        "TF_VAR_gcp_project_id": "GCP_PROJECT_ID",
        "TF_VAR_gcp_region": "GCP_REGION",
        "TF_VAR_neo4j_aura_client_id": "AURA_CLIENT_ID",
        "TF_VAR_neo4j_aura_client_secret": "AURA_CLIENT_SECRET",
        "TF_VAR_neo4j_aura_project_id": "AURA_PROJECT_ID",
        "TF_VAR_auradb_memory": "AURA_DB_MEMORY_GB",
        "TF_VAR_auradb_storage": "AURA_DB_STORAGE_GB",
        "TF_VAR_bigquery_dataset": "BIGQUERY_DATASET",
        "TF_VAR_auradb_name": "AURA_DB_NAME",
    }
    for terraform_name, dotenv_name in mappings.items():
        value = os.getenv(dotenv_name)
        if value is not None:
            if dotenv_name.endswith("_GB"):
                value = f"{value}GB" if value.isdigit() else value
            env[terraform_name] = value

    terraform = terraform_executable()
    terraform_dir = repo_root / "terraform"
    if args.command == "init":
        state_bucket = os.getenv("GCP_STATE_BUCKET", "").removeprefix("gs://").strip("/")
        if not state_bucket or "YOUR_" in state_bucket:
            raise RuntimeError("Set GCP_STATE_BUCKET in .env to an existing GCS bucket")
        command = [terraform, "init", f"-backend-config=bucket={state_bucket}", "-backend-config=prefix=springer/entity-resolution/poc"]
    elif args.command in {"store-db-password", "store-api-secret"}:
        if args.command == "store-db-password":
            secret_id = os.getenv("SECRET_MANAGER_AURA_DB_PASSWORD", "")
            output = run(
                [terraform, "output", "-raw", "auradb_initial_password"],
                env,
                capture=True,
                cwd=terraform_dir,
            )
            if output.returncode:
                raise RuntimeError("Could not read auradb_initial_password; run terraform apply first")
            secret_value = output.stdout.rstrip("\r\n")
        else:
            secret_id = os.getenv("SECRET_MANAGER_AURA_CLIENT_SECRET", "")
            secret_value = os.getenv("AURA_CLIENT_SECRET", "")
            if not secret_value or "YOUR_" in secret_value:
                raise RuntimeError("Set a valid AURA_CLIENT_SECRET in .env")
        if not secret_id or "YOUR_" in secret_id:
            raise RuntimeError("Set the matching Secret Manager secret resource name in .env")
        secret_id = secret_id.split("/versions/", 1)[0]
        secret_name = secret_id.rsplit("/", 1)[-1]
        secret_project = secret_id.split("/")[1] if secret_id.startswith("projects/") else os.getenv("GCP_PROJECT_ID", "")
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(secret_value)
            try:
                temp_path.chmod(0o600)
            except OSError:
                pass
            result = run([
                "gcloud", "secrets", "versions", "add", secret_name,
                f"--project={secret_project}", f"--data-file={temp_path}",
            ], env)
            if result.returncode:
                raise RuntimeError("Secret Manager upload failed; check gcloud auth and secret access")
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        print(f"Stored secret value in Secret Manager: {secret_id}")
        return
    else:
        if args.command in {"plan", "apply"}:
            required = ["GCP_PROJECT_ID", "AURA_CLIENT_ID", "AURA_CLIENT_SECRET"]
            missing = [name for name in required if not os.getenv(name) or "YOUR_" in os.getenv(name, "")]
            if missing:
                raise RuntimeError(f"Set valid values in .env before Terraform {args.command}: {', '.join(missing)}")
        if args.command == "validate":
            command = [terraform, "validate", "-no-color"]
        elif args.command == "apply":
            command = [terraform, "apply"]
        else:
            command = [terraform, "plan", "-input=false"]
        if args.command == "apply" and args.auto_approve:
            command.append("-auto-approve")

    result = run(command, env, cwd=terraform_dir)
    if result.returncode:
        raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()