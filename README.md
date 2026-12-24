# Springer Nature Research Integrity POC

A local, manually controlled proof of concept for AuraDB Professional, BigQuery, the Neo4j BigQuery-to-Neo4j Dataflow Flex Template, and short-lived Aura Graph Analytics sessions. The supported run path is PowerShell plus repository scripts, `gcloud`, `bq`, and `neo4j-cli`. There is no GitHub Actions deployment or Cloud Composer requirement.

## Recommended demo architecture

```mermaid
flowchart LR
    DEV[Local workstation<br/>PowerShell, Python, gcloud, bq, neo4j-cli]
    TF[Terraform<br/>GCP dataset, GCS, IAM, Secret Manager, AuraDB]
    CSV[(Repository CSV files)]
    BQ[(BigQuery<br/>springer_research_integrity)]
    DF[Dataflow Flex Template<br/>public worker IPs, europe-west2]
    SM[(Secret Manager<br/>Neo4j connection JSON)]
    AURA[(AuraDB Professional<br/>4 GB, 1 vCPU, 8 GB storage)]
    AGA[Aura Graph Analytics<br/>attached ephemeral session]
    QA[Local QA<br/>Dataflow state, graph counts, GDS results]

    DEV -->|.env + reviewed plan/apply| TF
    TF --> BQ
    TF --> SM
    TF --> AURA
    CSV -->|bq load| BQ
    BQ -->|jobSpecUri| DF
    SM -->|neo4jConnectionSecretId| DF
    DF -->|public Bolt with TLS| AURA
    DEV -->|Aura API credentials| AGA
    AURA <-->|remote projection and write-back| AGA
    DEV --> QA
    BQ --> QA
    DF --> QA
    AURA --> QA
    AGA --> QA

    classDef local fill:#d7efff,stroke:#146b8c,color:#111827,stroke-width:2px;
    classDef infra fill:#fff0c2,stroke:#a65b00,color:#111827,stroke-width:2px;
    classDef data fill:#dcf5df,stroke:#24733a,color:#111827,stroke-width:2px;
    classDef compute fill:#f5ddf4,stroke:#8a3880,color:#111827,stroke-width:2px;
    classDef qa fill:#ffe0d6,stroke:#a84224,color:#111827,stroke-width:2px;
    class DEV local;
    class TF infra;
    class CSV,BQ,SM,AURA data;
    class DF,AGA compute;
    class QA qa;
```

POC sizing: Google Cloud `europe-west2`; AuraDB Professional, 4 GB memory, 1 vCPU, 8 GB included storage. Analytics: WCC, FastRP/KNN, Louvain, PageRank and betweenness. Link prediction and persistent models are excluded. The [Neo4j BigQuery-to-Neo4j Dataflow Flex Template](https://neo4j.com/docs/dataflow-bigquery/current/) is batch/snapshot, not streaming; each run reads its BigQuery sources at a point in time.

### POC security boundaries

- This POC intentionally uses public service endpoints and public Dataflow worker IPs. The observed `europe-west2` default subnet has `privateIpGoogleAccess=False`; the runner uses it without `--disable-public-ips`.
- GCS public access prevention and uniform bucket-level access stay enabled. Job specs go to GCS; the Neo4j connection JSON, which contains the AuraDB password, goes only to Secret Manager.
- `.env`, generated configs and Terraform state are Git-ignored. Terraform state includes sensitive create-time Aura output; keep the configured GCS state bucket restricted and never download/share the state file.
- BigQuery loads use `--replace`. Use only the POC dataset.
- Terraform apply, Dataflow, AGA and graph reset are distinct cost/data-changing steps. Review before running. Reset is destructive.
- This is POC hardening, not a production network/security architecture. Rotate POC credentials afterward.

## Repository map

- `data/*.csv`: source data for all POC tables.
- `terraform/`: GCP dataset, staging bucket, service accounts, scoped IAM, Secret Manager and AuraDB Professional.
- `scripts/run_terraform.py`: loads Terraform variables from `.env` and uses the GCS state backend.
- `scripts/load_env.ps1`: loads `.env` into the current PowerShell process without displaying values.
- `scripts/sync_terraform_outputs.py`: syncs Terraform outputs to `.env`; stores the initial AuraDB password and Aura API secret in Secret Manager without printing them.
- `scripts/load_csv_to_bigquery.py`: creates the dataset if missing and replaces tables from repository CSVs.
- `scripts/generate_poc_config.py`: validates CSV headers, generates a full BigQuery-to-Neo4j job spec, uploads that spec to GCS, and stores the connection payload in Secret Manager.
- `scripts/run_dataflow_job.py`: starts the public Flex Template with explicit Terraform-managed staging/temp paths, region, subnet and worker identity.
- `scripts/run_aga_demo.py`: runs the attached AGA session, writes back results and cleans up.
- `scripts/verify_poc.py`: checks BigQuery, AuraDB, template/job spec, Secret Manager, optional Dataflow completion and optional graph QA.
- `scripts/run_cypher_file.py`: applies schema/backfill and ER/integrity Cypher to AuraDB.
- `scripts/reset_demo.py`: destructive reset; requires `--confirm`.

## 1. Install and authenticate

Run in PowerShell from the repository root. Activate the existing environment and install dependencies:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

gcloud auth application-default login
gcloud config set project fieldeng-csa-emea
gcloud auth application-default set-quota-project fieldeng-csa-emea
gcloud storage buckets describe gs://fieldeng-tf-state
Required tools: Python 3.11+, Terraform 1.14.8+, Google Cloud CLI (`gcloud`, `bq`) and Neo4j CLI (`neo4j-cli`). Terraform uses the [Neo4j Aura Labs provider](https://registry.terraform.io/providers/neo4j-labs/neo4jaura/latest), an experimental community provider.

## 2. Fill the pre-Terraform `.env` values

Copy `.env.example` only when `.env` does not already exist. Before Terraform plan/apply, fill:


| Variable                                                                     | Purpose                             |
| ------------------------------------------------------------------------------ | ------------------------------------- |
| `GCP_PROJECT_ID`, `GCP_REGION`, `GCP_STATE_BUCKET`                           | GCP provider and remote state       |
| `AURA_CLIENT_ID`, `AURA_CLIENT_SECRET`                                       | Neo4j Aura Terraform provider       |
| `AURA_PROJECT_ID`                                                            | Aura project that owns the instance |
| `AURA_DB_MEMORY_GB=4`, `AURA_DB_STORAGE_GB=8`, `AURA_DB_REGION=europe-west2` | AuraDB Professional sizing          |
| `BIGQUERY_DATASET=springer_research_integrity`                               | Dedicated POC dataset               |

Terraform creates a new AuraDB named `springer-entity-resolution`. It does not adopt the existing URI in `.env`. If the goal is to manage an existing Aura instance, stop and import/adopt it into state before applying.

Load `.env` into this PowerShell process, then authenticate Google Cloud and confirm that the state bucket is accessible:

```powershell
. .\scripts\load_env.ps1
gcloud auth login
gcloud auth application-default login
gcloud config set project $env:GCP_PROJECT_ID
gcloud auth application-default set-quota-project $env:GCP_PROJECT_ID
$env:CLOUDSDK_METRICS_ENVIRONMENT = "datacloud.vscode"
gcloud storage buckets describe $env:GCP_STATE_BUCKET
```

## 3. Build infrastructure

The wrapper reads `.env` and maps its values to `TF_VAR_*`. Do not copy secrets into `terraform.tfvars` or command arguments.

```powershell
python scripts/run_terraform.py init
python scripts/run_terraform.py validate
python scripts/run_terraform.py plan
```

Inspect the plan for unexpected replacements or destroys. Then apply interactively and review Terraform's confirmation prompt:

```powershell
python scripts/run_terraform.py apply
```

Do not use `--auto-approve`. Aura has `prevent_destroy`. Terraform state is stored in the configured GCS backend and contains sensitive Aura creation output.

Sync the Aura URI/username/password, worker identities, generated bucket paths, and Secret Manager versions back into local `.env`:

```powershell
python scripts/sync_terraform_outputs.py
```

This uses the create-time Terraform output once to add the AuraDB password to Secret Manager and writes the local `.env` with restrictive permissions where supported. It does not print the secret values.

Reload the updated `.env` values into the active PowerShell process:

```powershell
. .\scripts\load_env.ps1
```

## 4. Verify AuraDB with Neo4j CLI

Store a local CLI connection profile from `.env` without placing the password in shell history, then test Bolt and inspect the schema:

```powershell
neo4j-cli credential dbms add --name springer-poc --env .env --rw
neo4j-cli query --credential springer-poc "RETURN 1 AS connected" --format table
neo4j-cli query :schema --credential springer-poc --format toon
```

The CLI credential is stored in the local user profile, not the repo.

## 5. Load repository data to BigQuery

Terraform creates the dataset; the loader checks for it and creates it only if absent. It then replaces same-named tables from `data/*.csv`, so only use this command against the dedicated POC dataset:

The installed `bq` CLI does not support job labels on `bq load`. The loader labels the dataset when it creates it and applies the `datacloud:vscode` resource label to each loaded table instead.

```powershell
python scripts/load_csv_to_bigquery.py `
  --project $env:GCP_PROJECT_ID `
  --dataset $env:BIGQUERY_DATASET `
  --location $env:GCP_REGION `
  --data-dir data
```

Verify the tables exist:

```powershell
bq ls --project_id=fieldeng-csa-emea springer_research_integrity
```

## 6. Generate the Dataflow job spec and connection secret

The generator builds BigQuery queries for all repository CSV tables, checks every referenced column against CSV headers, and creates idempotent `MERGE` node/relationship queries. It uploads only the non-secret job spec to the GCS config path. The Neo4j connection JSON is added as a Secret Manager version and removed from its temporary file.

```powershell
python scripts/generate_poc_config.py --env-file .env --output-dir config/generated --upload
```

Run preflight checks:

```powershell
python scripts/verify_poc.py
```

This verifies the BigQuery dataset, public AuraDB Bolt connection, template object, generated job spec and Secret Manager connection version. It does not launch Dataflow, reset AuraDB or create an AGA session.

## 7. Apply schema and load BigQuery data through Dataflow

Create constraints/indexes before importing nodes and relationships:

```powershell
python scripts/run_cypher_file.py --target auradb --file cypher/01_constraints_indexes.cypher
```

The POC Dataflow launch uses the Terraform-managed bucket for both `--staging-location` and `--temp-location`. Its worker identity needs both `roles/storage.objectAdmin` for object operations and bucket-scoped `roles/storage.bucketViewer` for the `storage.buckets.get` check performed by Beam. Terraform grants both roles on this bucket. It also uses the verified `europe-west2` default subnet and public worker IPs. It intentionally omits `--disable-public-ips` because this subnet has Private Google Access disabled. Launch the documented regional Flex Template:

```powershell
python scripts/run_dataflow_job.py
```

The template is batch/snapshot. Wait for the job to finish before downstream Cypher. List jobs and capture the matching ID:

```powershell
gcloud dataflow jobs list `
  --project=fieldeng-csa-emea `
  --region=europe-west2 `
  --format="table(id,name,currentState)"
```

Set `DATAFLOW_JOB_ID` in `.env`, set `POC_VERIFY_DATAFLOW_JOB=true`, then run `python scripts/verify_poc.py`. Continue only when the state is `JOB_STATE_DONE`.

## 8. Run ER and Aura Graph Analytics

After Dataflow completes, backfill normalized fields, run ER and integrity queries, then create the attached AGA session:

```powershell
python scripts/run_cypher_file.py --target auradb --file cypher/00_backfill_canonical.cypher
python scripts/run_cypher_file.py --target auradb --file cypher/03_entity_resolution_queries.cypher
python scripts/run_cypher_file.py --target auradb --file cypher/05_integrity_competitive_queries.cypher
python scripts/run_aga_demo.py
```

The AGA runner uses `AURA_CLIENT_ID`, `AURA_CLIENT_SECRET` and `AURA_PROJECT_ID`; it attaches to AuraDB, remotely projects researcher/citation subgraphs, executes WCC, FastRP/KNN, Louvain, PageRank and betweenness, writes results back, then drops projections and deletes the session. Sessions are billable; keep the configured TTL bounded.

Enable graph QA after analytics and run the verifier plus output assertions:

```powershell
# Set POC_VERIFY_GRAPH=true in .env first
python scripts/verify_poc.py
python scripts/validate_demo.py --require-algorithms
neo4j-cli query --credential springer-poc "MATCH (n:Researcher) RETURN count(n) AS researchers" --format table
neo4j-cli query --credential springer-poc "MATCH (n:GoldenResearcher) RETURN count(n) AS goldenResearchers" --format table
```

Leave `POC_VERIFY_AGA=false` during post-run QA; setting it true creates another billable session. Leave `POC_RUN_RESET=false`. A deliberate graph reset is separate and destructive:

```powershell
python scripts/reset_demo.py --confirm
```

## POC security checklist

- Do not commit `.env`, Terraform state, `config/generated/`, or credential output.
- Keep the state bucket restricted; it contains sensitive Terraform state.
- Do not upload `neo4j-connection.json` to GCS or include it in logs.
- Use the dedicated POC BigQuery dataset because loader tables are replaced.
- Keep Terraform apply interactive, Dataflow launch deliberate and AGA TTL bounded.
- After the POC, rotate AuraDB/Aura API credentials and remove temporary local CLI credentials.
- No GitHub Actions workflow is required; all steps above run locally with PowerShell, Google Cloud CLI, Neo4j CLI and repo scripts.
