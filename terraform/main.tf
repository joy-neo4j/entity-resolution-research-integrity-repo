locals {
  name_prefix = "${var.environment}-springer"
  common_labels = {
    environment = var.environment
    customer    = "springer-nature"
    workload    = "entity-resolution"
  }
}

resource "google_project_service" "required" {
  for_each = toset([
    "bigquery.googleapis.com",
    "compute.googleapis.com",
    "dataflow.googleapis.com",
    "iam.googleapis.com",
    "logging.googleapis.com",
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
  ])

  project                    = var.gcp_project_id
  service                    = each.value
  disable_on_destroy         = false
  disable_dependent_services = false
}

resource "google_storage_bucket" "dataflow" {
  name                        = "${var.gcp_project_id}-${var.environment}-neo4j-dataflow"
  location                    = upper(var.gcp_region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  soft_delete_policy {
    retention_duration_seconds = 604800
  }

  labels     = local.common_labels
  depends_on = [google_project_service.required]
}

resource "google_bigquery_dataset" "demo" {
  dataset_id                 = var.bigquery_dataset
  location                   = upper(var.gcp_region)
  delete_contents_on_destroy = false

  labels     = local.common_labels
  depends_on = [google_project_service.required]
}

resource "google_service_account" "dataflow" {
  account_id   = "springer-neo4j-dataflow"
  display_name = "Springer Neo4j Dataflow"
}

resource "google_project_iam_member" "dataflow_worker" {
  project = var.gcp_project_id
  role    = "roles/dataflow.worker"
  member  = "serviceAccount:${google_service_account.dataflow.email}"
}

resource "google_project_iam_member" "dataflow_bigquery_user" {
  project = var.gcp_project_id
  role    = "roles/bigquery.user"
  member  = "serviceAccount:${google_service_account.dataflow.email}"
}

resource "google_bigquery_dataset_iam_member" "dataflow_dataset_viewer" {
  project    = var.gcp_project_id
  dataset_id = google_bigquery_dataset.demo.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.dataflow.email}"
}

resource "google_storage_bucket_iam_member" "dataflow_bucket" {
  bucket = google_storage_bucket.dataflow.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.dataflow.email}"
}

resource "google_storage_bucket_iam_member" "dataflow_bucket_viewer" {
  bucket = google_storage_bucket.dataflow.name
  role   = "roles/storage.bucketViewer"
  member = "serviceAccount:${google_service_account.dataflow.email}"
}

resource "google_secret_manager_secret" "aura_db_password" {
  secret_id = "springer-aura-db-password"

  replication {
    auto {}
  }

  labels     = local.common_labels
  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret" "aura_client_secret" {
  secret_id = "springer-aura-client-secret"

  replication {
    auto {}
  }

  labels     = local.common_labels
  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret" "neo4j_connection" {
  secret_id = "springer-neo4j-connection"

  replication {
    auto {}
  }

  labels     = local.common_labels
  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_iam_member" "dataflow_connection_accessor" {
  secret_id = google_secret_manager_secret.neo4j_connection.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.dataflow.email}"
}

data "neo4jaura_projects" "this" {}

resource "neo4jaura_instance" "auradb" {
  name                   = var.auradb_name
  cloud_provider         = "gcp"
  region                 = var.gcp_region
  memory                 = var.auradb_memory
  storage                = var.auradb_storage
  type                   = "professional-db"
  version                = "5"
  graph_analytics_plugin = true
  project_id             = var.neo4j_aura_project_id != "" ? var.neo4j_aura_project_id : data.neo4jaura_projects.this.projects.0.id

  lifecycle {
    prevent_destroy = true
  }
}

output "auradb_connection_url" {
  value = neo4jaura_instance.auradb.connection_url
}

output "auradb_instance_id" {
  value = neo4jaura_instance.auradb.instance_id
}

output "auradb_username" {
  value = neo4jaura_instance.auradb.username
}

output "auradb_initial_password" {
  value     = neo4jaura_instance.auradb.password
  sensitive = true
}

output "auradb_password_secret_id" {
  value = google_secret_manager_secret.aura_db_password.id
}

output "aura_client_secret_id" {
  value = google_secret_manager_secret.aura_client_secret.id
}

output "neo4j_connection_secret_id" {
  value = google_secret_manager_secret.neo4j_connection.id
}

output "dataflow_service_account" {
  value = google_service_account.dataflow.email
}

output "dataflow_staging_bucket" {
  value = google_storage_bucket.dataflow.url
}
