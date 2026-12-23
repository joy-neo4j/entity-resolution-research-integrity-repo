import argparse
import csv
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from dotenv import load_dotenv


NODES = {
    "researchers": ("Researcher", "researcherId", "researcherId", ["firstName", "lastName", "suffix"], {}),
    "institutions": ("Institution", "instId", "instId", ["name", "country", "city"], {}),
    "papers": ("Paper", "doi", "doi", ["title", "journal"], {"year": "toInteger(row.year)"}),
    "targets": ("Target", "symbol", "symbol", ["name"], {}),
    "phenotypes": ("Phenotype", "phenotypeId", "phenotypeId", ["name", "meshId"], {}),
    "companies": ("Company", "companyId", "companyId", ["name", "country"], {}),
    "drugs": ("Drug", "codeName", "codeName", ["name", "phase"], {}),
    "patents": ("Patent", "patentNumber", "patentNumber", ["title"], {"filingDate": "date(row.filingDate)"}),
    "orcids": ("ORCID", "orcid", "value", [], {}),
    "emails": ("Email", "email", "address", [], {}),
}

RELATIONSHIPS = [
    ("orcids", "HAS_ORCID", "Researcher", "researcherId", "ORCID", "orcid", {}),
    ("emails", "HAS_EMAIL", "Researcher", "researcherId", "Email", "email", {}),
    ("affiliations", "AFFILIATED_WITH", "Researcher", "researcherId", "Institution", "instId", {"year": "toInteger(row.year)"}),
    ("authorship", "AUTHORED", "Researcher", "researcherId", "Paper", "doi", {"position": "toInteger(row.position)"}),
    ("citations", "CITES", "Paper", "sourceDoi", "Paper", "targetDoi", {}),
    ("paper_targets", "STUDIES_TARGET", "Paper", "doi", "Target", "targetSymbol", {}),
    ("drug_targets", "HAS_TARGET", "Drug", "codeName", "Target", "targetSymbol", {}),
    ("drug_treats", "TREATS", "Drug", "codeName", "Phenotype", "phenotypeId", {}),
    ("drug_companies", "DEVELOPED_BY", "Drug", "codeName", "Company", "companyId", {}),
    ("patent_targets", "TARGETS", "Patent", "patentNumber", "Target", "targetSymbol", {}),
    ("patent_companies", "ASSIGNED_TO", "Patent", "patentNumber", "Company", "companyId", {}),
    ("inventorship", "INVENTED", "Researcher", "researcherId", "Patent", "patentNumber", {}),
]


def build_spec(project: str, dataset: str, data_dir: Path) -> dict:
    csv_files = {path.stem: path for path in data_dir.glob("*.csv")}
    required_tables = set(NODES) | {item[0] for item in RELATIONSHIPS}
    missing_tables = sorted(required_tables - set(csv_files))
    if missing_tables:
        raise RuntimeError(f"Missing CSV tables: {', '.join(missing_tables)}")

    headers = {}
    for table, path in csv_files.items():
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            headers[table] = set(next(csv.reader(csv_file), []))

    sources = [
        {
            "type": "bigquery",
            "name": table,
            "query": f"SELECT * FROM `{project}.{dataset}.{table}`",
        }
        for table in sorted(csv_files)
    ]

    targets = []
    for source, (label, source_key, node_key, string_props, converted_props) in NODES.items():
        required_columns = {source_key, *string_props, *converted_props}
        absent = sorted(required_columns - headers[source])
        if absent:
            raise RuntimeError(f"{source}.csv is missing columns: {', '.join(absent)}")

        assignments = [f"n.{prop} = row.{prop}" for prop in string_props]
        assignments.extend(f"n.{prop} = {expression}" for prop, expression in converted_props.items())
        set_clause = " SET " + ", ".join(assignments) if assignments else ""
        query = f"UNWIND $rows AS row MERGE (n:{label} {{{node_key}: row.{source_key}}}){set_clause}"
        targets.append({"custom_query": {"source": source, "name": f"merge_{label}", "query": query}})

    for source, rel_type, from_label, from_key, to_label, to_key, properties in RELATIONSHIPS:
        required_columns = {from_key, to_key, *properties}
        absent = sorted(required_columns - headers[source])
        if absent:
            raise RuntimeError(f"{source}.csv is missing columns: {', '.join(absent)}")
        rel_props = ""
        if properties:
            rel_props = " {" + ", ".join(f"{key}: {expr}" for key, expr in properties.items()) + "}"
        query = (
            f"UNWIND $rows AS row MATCH (a:{from_label} {{{from_key}: row.{from_key}}}) "
            f"MATCH (b:{to_label} {{{to_key}: row.{to_key}}}) "
            f"MERGE (a)-[:{rel_type}{rel_props}]->(b)"
        )
        targets.append({"custom_query": {"source": source, "name": f"merge_{rel_type}", "query": query}})

    return {
        "config": {"reset_db": False, "index_all_properties": False},
        "sources": sources,
        "targets": targets,
    }


def update_env_file(path: Path, values: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    written = set()
    updated = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0]
            if key in values:
                updated.append(f"{key}={values[key]}")
                written.add(key)
                continue
        updated.append(line)
    updated.extend(f"{key}={value}" for key, value in values.items() if key not in written)
    path.write_text("\n".join(updated) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def run_gcloud(command: list[str], *, capture: bool = False) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["CLOUDSDK_METRICS_ENVIRONMENT"] = " ".join(
        filter(None, [env.get("CLOUDSDK_METRICS_ENVIRONMENT"), "datacloud.vscode"])
    )
    try:
        return subprocess.run(
            command,
            check=False,
            capture_output=capture,
            text=True,
            env=env,
            shell=(os.name == "nt"),
        )
    except OSError as exc:
        raise RuntimeError(f"Could not start gcloud: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate POC Dataflow job-spec and connection JSON")
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--output-dir", default="config/generated")
    parser.add_argument("--upload", action="store_true", help="Upload job spec to GCS and connection JSON to Secret Manager")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    load_dotenv(dotenv_path=repo_root / args.env_file, override=True)

    project = os.getenv("GCP_PROJECT_ID") or os.getenv("BIGQUERY_PROJECT_ID")
    dataset = os.getenv("BIGQUERY_DATASET", "springer_research_integrity")
    uri = os.getenv("AURA_DB_URI") or os.getenv("NEO4J_URI")
    username = os.getenv("AURA_DB_USERNAME") or os.getenv("NEO4J_USERNAME", "neo4j")
    password = os.getenv("AURA_DB_PASSWORD")

    if not project or project.startswith("YOUR_"):
        raise RuntimeError("GCP_PROJECT_ID is required")
    if not uri or uri.startswith("neo4j+s://YOUR_"):
        raise RuntimeError("AURA_DB_URI is required")
    if not password or password.startswith("YOUR_"):
        raise RuntimeError("AURA_DB_PASSWORD is required")

    output_dir = repo_root / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        output_dir.chmod(0o700)
    except OSError:
        pass

    if not re.fullmatch(r"[A-Za-z0-9_-]+", project):
        raise RuntimeError("GCP project id contains unsupported characters")
    if not re.fullmatch(r"[A-Za-z0-9_]+", dataset):
        raise RuntimeError("BigQuery dataset id contains unsupported characters")

    data_dir = repo_root / "data"
    job_spec = build_spec(project, dataset, data_dir)

    job_spec_path = output_dir / "job-spec.json"
    job_spec_path.write_text(json.dumps(job_spec, indent=2) + "\n", encoding="utf-8")

    connection = {
        "server_url": uri,
        "database": os.getenv("AURA_DB_DATABASE", "neo4j"),
        "auth_type": "basic",
        "username": username,
        "pwd": password,
    }
    print(f"Generated {job_spec_path}")

    if args.upload:
        config_uri = os.getenv("GCS_DATAFLOW_TEMPLATE_CONFIG_URI")
        secret_id = os.getenv("SECRET_MANAGER_NEO4J_CONNECTION")
        if not config_uri or "YOUR_" in config_uri:
            raise RuntimeError("GCS_DATAFLOW_TEMPLATE_CONFIG_URI is required for --upload")
        if not secret_id or "YOUR_" in secret_id:
            raise RuntimeError("SECRET_MANAGER_NEO4J_CONNECTION is required for --upload")

        job_spec_uri = config_uri.rstrip("/") + "/job-spec.json"
        upload_result = run_gcloud(["gcloud", "storage", "cp", str(job_spec_path), job_spec_uri])
        if upload_result.returncode:
            raise RuntimeError("Could not upload the Dataflow job spec to GCS")

        secret_parts = secret_id.split("/")
        if len(secret_parts) >= 4 and secret_parts[0] == "projects" and secret_parts[2] == "secrets":
            secret_project = secret_parts[1]
            secret_name = secret_parts[3]
        else:
            secret_project = project
            secret_name = secret_id

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(json.dumps(connection))
                temp_file.flush()
            try:
                temp_path.chmod(0o600)
            except OSError:
                pass
            secret_result = run_gcloud(
                [
                    "gcloud", "secrets", "versions", "add", secret_name,
                    f"--project={secret_project}", f"--data-file={temp_path}",
                ],
                capture_output=True,
            )
            if secret_result.returncode:
                raise RuntimeError("Could not store the Neo4j connection JSON in Secret Manager")
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        print(f"Uploaded job specification: {job_spec_uri}")
        print(f"Stored Neo4j connection JSON in Secret Manager: {secret_id}")
        update_env_file(
            repo_root / args.env_file,
            {
                "DATAFLOW_JOB_SPEC_URI": job_spec_uri,
                "DATAFLOW_NEO4J_CONNECTION_SECRET_ID": secret_id.rstrip("/") + "/versions/latest",
            },
        )


if __name__ == "__main__":
    main()
