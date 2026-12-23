variable "gcp_project_id" {
  type = string
}

variable "gcp_region" {
  type    = string
  default = "europe-west2"
}

variable "environment" {
  type    = string
  default = "demo"
}

variable "neo4j_aura_client_id" {
  type      = string
  sensitive = true
}

variable "neo4j_aura_client_secret" {
  type      = string
  sensitive = true
}

variable "neo4j_aura_project_id" {
  type = string
}

variable "auradb_name" {
  type    = string
  default = "springer-entity-resolution"
}

variable "auradb_memory" {
  type    = string
  default = "4GB"
}

variable "auradb_storage" {
  type    = string
  default = "8GB"
}

variable "bigquery_dataset" {
  type    = string
  default = "springer_research_integrity"
}

