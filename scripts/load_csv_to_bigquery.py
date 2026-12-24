import argparse
import os
import subprocess
from pathlib import Path


def run(command: list[str], check: bool = True) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["CLOUDSDK_METRICS_ENVIRONMENT"] = " ".join(
        filter(None, [env.get("CLOUDSDK_METRICS_ENVIRONMENT"), "datacloud.vscode"])
    )
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        env=env,
        shell=(os.name == "nt"),
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="")
    if check and result.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(command)}")
    return result


def ensure_dataset(project: str, dataset: str, location: str, labels: list[str]) -> None:
    dataset_ref = f"{project}:{dataset}"
    result = run(["bq", "show", "--format=prettyjson", dataset_ref], check=False)
    if result.returncode == 0:
        print(f"Using existing BigQuery dataset {dataset_ref}")
        return
    output = f"{result.stdout}\n{result.stderr}".lower()
    if "not found" not in output and "notfound" not in output:
        raise RuntimeError(f"Could not inspect BigQuery dataset {dataset_ref}; refusing to create it")
    run([
        "bq", "--location", location, "mk", "--dataset", *labels, dataset_ref,
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description="Load repository demo CSV files into BigQuery")
    parser.add_argument("--project", default=os.getenv("GCP_PROJECT_ID") or os.getenv("BIGQUERY_PROJECT_ID"))
    parser.add_argument("--dataset", default=os.getenv("BIGQUERY_DATASET", "springer_research_integrity"))
    parser.add_argument("--location", default=os.getenv("GCP_REGION", "europe-west2"))
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()

    if not args.project:
        raise RuntimeError("Provide --project or set GCP_PROJECT_ID/BIGQUERY_PROJECT_ID")

    repo_root = Path(__file__).resolve().parents[1]
    data_dir = Path(args.data_dir)
    if not data_dir.is_absolute():
        data_dir = repo_root / data_dir

    dataset_label = ["--label=datacloud:vscode"]
    ensure_dataset(args.project, args.dataset, args.location, dataset_label)

    csv_files = sorted(data_dir.glob("*.csv"))
    if not csv_files:
        raise RuntimeError(f"No CSV files found in {data_dir}")

    for csv_file in csv_files:
        table = csv_file.stem
        run([
            "bq",
            "--location", args.location,
            "load",
            "--replace",
            "--autodetect",
            "--source_format=CSV",
            "--skip_leading_rows=1",
            f"{args.project}:{args.dataset}.{table}",
            str(csv_file),
        ])
        print(f"Loaded {csv_file.name} -> {args.project}:{args.dataset}.{table}")
        run([
            "bq", "update", "--set_label", "datacloud:vscode",
            f"{args.project}:{args.dataset}.{table}",
        ])


if __name__ == "__main__":
    main()
