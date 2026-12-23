import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset a Neo4j demo graph")
    parser.add_argument("--confirm", action="store_true", help="Confirm graph deletion")
    args = parser.parse_args()

    if not args.confirm:
        raise SystemExit("Refusing to reset without --confirm")

    load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env")
    uri = os.getenv("AURA_DB_URI") or os.getenv("NEO4J_URI")
    user = os.getenv("AURA_DB_USERNAME") or os.getenv("NEO4J_USERNAME")
    password = os.getenv("AURA_DB_PASSWORD") or os.getenv("NEO4J_PASSWORD")
    database = os.getenv("AURA_DB_DATABASE") or os.getenv("NEO4J_DATABASE") or "neo4j"

    if not all([uri, user, password]):
        raise RuntimeError("Missing AuraDB connection variables")

    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        with driver.session(database=database) as session:
            session.run("MATCH (n) DETACH DELETE n").consume()
            print("Graph reset complete.")


if __name__ == "__main__":
    main()
