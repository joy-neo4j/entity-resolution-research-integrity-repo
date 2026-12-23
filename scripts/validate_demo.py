import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase


QUERIES = {
    "researchers": "MATCH (n:Researcher) RETURN count(n) AS count",
    "papers": "MATCH (n:Paper) RETURN count(n) AS count",
    "golden_researchers": "MATCH (n:GoldenResearcher) RETURN count(n) AS count",
    "wcc_resolved": "MATCH (n:Researcher) WHERE n.entityId IS NOT NULL RETURN count(n) AS count",
    "louvain": "MATCH (n:Researcher) WHERE n.communityId IS NOT NULL RETURN count(n) AS count",
    "pagerank": "MATCH (n:Researcher) WHERE n.citationPageRank IS NOT NULL RETURN count(n) AS count",
    "betweenness": "MATCH (n:Researcher) WHERE n.citationBetweenness IS NOT NULL RETURN count(n) AS count",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the Springer Neo4j demo graph")
    parser.add_argument("--require-algorithms", action="store_true")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    load_dotenv(dotenv_path=repo_root / ".env")

    uri = os.getenv("AURA_DB_URI") or os.getenv("NEO4J_URI")
    user = os.getenv("AURA_DB_USERNAME") or os.getenv("NEO4J_USERNAME")
    password = os.getenv("AURA_DB_PASSWORD") or os.getenv("NEO4J_PASSWORD")
    database = os.getenv("AURA_DB_DATABASE") or os.getenv("NEO4J_DATABASE") or "neo4j"

    if not all([uri, user, password]):
        raise RuntimeError("Missing AuraDB connection variables")

    counts = {}
    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        with driver.session(database=database) as session:
            for name, query in QUERIES.items():
                counts[name] = session.run(query).single()["count"]

    print(counts)

    if counts["researchers"] == 0:
        raise RuntimeError("No Researcher nodes were loaded")

    if args.require_algorithms:
        required = ["wcc_resolved", "louvain", "pagerank", "betweenness"]
        missing = [name for name in required if counts[name] == 0]
        if missing:
            raise RuntimeError(f"Missing algorithm evidence: {', '.join(missing)}")


if __name__ == "__main__":
    main()
