terraform {
  required_version = ">= 1.14.8"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
    neo4jaura = {
      source  = "neo4j-labs/neo4jaura"
      version = "1.2.0"
    }
  }
}

provider "google" {
  project = var.gcp_project_id
  region  = var.gcp_region
}

provider "neo4jaura" {
  client_id        = var.neo4j_aura_client_id
  client_secret    = var.neo4j_aura_client_secret
  instance_timeout = 1200
}
