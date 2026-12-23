# Plan: Springer Nature AuraDB Pro Full Demo

## Status

Implementation target: a repeatable Springer Nature demonstration using a persistent AuraDB Professional instance, public Google Cloud Dataflow and BigQuery access, and ephemeral Aura Graph Analytics sessions.

## Confirmed scope

- AuraDB tier: Professional
- Cloud provider: Google Cloud
- Region: `europe-west2`
- AuraDB memory: 4 GB
- AuraDB vCPU: 1
- AuraDB storage: 8 GB
- Network: public POC connectivity for AuraDB, GCP Dataflow and Aura API endpoints
- Graph data: maximize usable demo graph within 4 GB memory and 8 GB storage
- Included algorithms: WCC, KNN, Louvain, PageRank, betweenness
- Excluded: link prediction and persistent trained-model hosting

## Architecture

Terraform owns GCP foundation and the persistent AuraDB resource. Airflow/Cloud Composer owns orchestration and the lifecycle of Aura Graph Analytics sessions. Dataflow owns batch movement from BigQuery to AuraDB.

```text
BigQuery canonical views
  -> public Google Cloud Dataflow Flex Template
  -> persistent AuraDB Professional 4 GB / 8 GB
  <- Airflow/Cloud Composer
  -> Aura Graph Analytics attached session
  -> WCC / KNN / Louvain / PageRank / Betweenness
  -> write-back properties and relationships to AuraDB
  -> delete session
```

## Implementation structure

- `terraform/providers.tf`: Google, Neo4j Aura and backend constraints.
- `terraform/variables.tf`: GCP, BigQuery, public Dataflow and AuraDB inputs.
- `terraform/main.tf`: GCP foundation, GCS, Secret Manager, IAM, Dataflow launch support and AuraDB Professional.
- `terraform/terraform.tfvars.example`: non-secret example values.
- `config/neo4j_connection.json.example`: Dataflow connection metadata.
- `config/dataflow_job_description.json.example`: BigQuery-to-Neo4j mappings.
- `airflow/dags/springer_neo4j_demo_pipeline.py`: orchestration and AGA session lifecycle.
- `scripts/reset_demo.py`: reset graph to a known state.
- `scripts/validate_demo.py`: load, ER, analytics and cleanup validation.

## GCP implementation

1. Enable BigQuery, Dataflow, Compute, GCS, IAM, Secret Manager and logging APIs.
2. Create separate least-privilege identities for Terraform, Dataflow, Airflow and validation.
3. Use public Dataflow networking and public GCP/Aura endpoints for the POC.
4. Create GCS staging, temporary and configuration buckets.
5. Store the AuraDB password and Aura API secret in Secret Manager.
6. Expose only secret resource IDs and service-account identities in environment variables.
7. Launch the documented Neo4j BigQuery-to-Neo4j Dataflow Flex Template.
- Configure worker service account, public networking, machine type and maximum workers.

## AuraDB implementation

1. Use the Neo4j Labs Terraform provider and `neo4jaura_instance` resource.
2. Provision `professional-db` with GCP, `europe-west2`, `4GB` memory and `8GB` storage.
3. Capture initial credentials only when the instance is created and store them in Secret Manager.
4. Set `prevent_destroy` for the managed instance.
5. Import an existing instance instead of recreating it when data already exists.
6. Export connection URL and instance ID as Terraform outputs only; never output the live password outside secret handling.

## Dataflow implementation

- Use the Neo4j BigQuery-to-Neo4j Flex Template for batch loading.
- Use canonical BigQuery views or tables for researchers, identifiers, affiliations, papers, citations, inventions and companies.
- Write separate connection metadata and job-description JSON files.
- Use idempotent MERGE mappings for reruns.
- Apply constraints before bulk loading when practical.
- Run backfill immediately after loading and before entity-resolution queries.
- Record node and relationship counts after every load.

## AGA implementation

- Use `GdsSessions` with `AURA_CLIENT_ID`, `AURA_CLIENT_SECRET` and `AURA_PROJECT_ID`.
- Attach the session to the persistent AuraDB using `DbmsConnectionInfo`.
- Use a one-hour default TTL and a maximum of one hour for the demo.
- Estimate memory from actual graph node and relationship counts.
- Remote-project only the required researcher/citation subgraph.
- Run WCC, FastRP for KNN support, Louvain, PageRank and betweenness.
- Write results back to AuraDB.
- Delete the session on success and failure.
- Exclude link prediction and persistent model storage.

## Airflow implementation

Tasks:

1. Preflight configuration and public-endpoint checks.
2. Launch Dataflow and wait for completion.
3. Apply constraints and canonical backfill.
4. Validate load and named story records.
5. Estimate AGA memory and create/reconnect the session.
6. Project the graph and run the approved algorithms.
7. Verify write-back and query evidence.
8. Delete the session.
9. Emit an evidence summary and cleanup status.

## Credential contract

Runtime variables:

- GCP project, region, state bucket and GCS paths
- BigQuery dataset and table names
- Dataflow region, public networking, service account, machine type and worker limit
- AuraDB URI, username, password and database
- Aura API client ID, client secret and project ID
- AGA memory, TTL and session-name prefix
- Secret Manager resource IDs
- Terraform variable equivalents

Secrets must not be committed to `.env.example`, source control, Terraform state where avoidable, logs or screenshots.

## Validation gates

1. Terraform format and validation pass.
2. Terraform plan contains no unintended replacement or destroy.
3. Public Dataflow workers reach AuraDB public Bolt endpoint.
4. AuraDB is running in `europe-west2` with 4 GB memory and 8 GB storage.
5. Dataflow load counts reconcile with canonical BigQuery source counts.
6. Reruns are idempotent.
7. Canonical backfill and ER evidence complete.
8. AGA session creation and deletion succeed.
9. WCC, KNN, Louvain, PageRank and betweenness produce named evidence.
10. Graph storage remains within 8 GB.
11. Reset/load/analysis/cleanup succeeds twice from a known state.

## Implementation status

- [x] Terraform GCP and AuraDB scaffold
- [x] Public POC endpoints and service identities
- [x] Secret Manager secret resources
- [x] BigQuery canonical source contract - repository CSV headers and `scripts/load_csv_to_bigquery.py` are mapped
- [x] Dataflow launch configuration - confirmed Google Flex Template parameters and Airflow launch scaffold
- [x] Airflow demo DAG scaffold
- [x] Backfill and ER pipeline integration
- [x] AGA 2.x-compatible session runner
- [x] Link-prediction workflow removal
- [x] Reset and validation scripts
- [x] README and runbook updates
- [ ] Live infrastructure apply - requires explicit deployment approval
- [ ] Demo rehearsal validation - requires live AuraDB, public GCP workers and customer-approved source data

## Validation evidence

- Terraform 1.17.3 installed.
- `terraform init -backend=false` succeeded.
- `terraform fmt -check` passed.
- `terraform validate` passed with placeholder variables.
- A live, refreshless Terraform plan succeeded with the active GCP account/project.
- Live plan summary: 23 resources to add, 0 to change, 0 to destroy.
- Python script and DAG compilation passed.
- No implementation source contained `verify=False`, SSL-disabling helpers or executable link-prediction procedures.
