import os
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from graphdatascience.session import (
    AuraAPICredentials,
    DbmsConnectionInfo,
    GdsSessions,
    SessionMemory,
)


def aura_instance_id(uri: str) -> str:
    return urlparse(uri).hostname.split(".")[0]


def session_memory(value: str) -> SessionMemory:
    normalized = value.strip().lower().removeprefix("m_").removesuffix("gb")
    try:
        return getattr(SessionMemory, f"m_{normalized}GB")
    except AttributeError as exc:
        raise ValueError(f"Unsupported AGA_SESSION_MEMORY value: {value}") from exc


def project_cypher_graph(gds, graph_name: str, query: str):
    graph, result = gds.graph.project.cypher(
        graph_name=graph_name,
        query=query,
        overwrite=True,
    )
    print(
        f"Projected {graph_name}: {result['nodeCount']} nodes, "
        f"{result['relationshipCount']} relationships"
    )
    return graph


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    load_dotenv(dotenv_path=repo_root / ".env")

    client_id = os.getenv("AURA_CLIENT_ID")
    client_secret = os.getenv("AURA_CLIENT_SECRET")
    project_id = os.getenv("AURA_PROJECT_ID")
    uri = os.getenv("AURA_DB_URI") or os.getenv("NEO4J_URI")
    username = os.getenv("AURA_DB_USERNAME") or os.getenv("NEO4J_USERNAME")
    password = os.getenv("AURA_DB_PASSWORD") or os.getenv("NEO4J_PASSWORD")
    database = os.getenv("AURA_DB_DATABASE") or os.getenv("NEO4J_DATABASE") or "neo4j"
    ttl_seconds = int(os.getenv("AGA_SESSION_TTL", "3600"))

    if not all([client_id, client_secret, uri, username, password]):
        raise RuntimeError("Missing Aura API or AuraDB connection variables")

    api_credentials = AuraAPICredentials(client_id, client_secret, project_id=project_id)
    sessions = GdsSessions(api_credentials=api_credentials)

    memory = session_memory(os.getenv("AGA_SESSION_MEMORY", "m_4GB"))
    db_connection = DbmsConnectionInfo(
        aura_instance_id=aura_instance_id(uri),
        username=username,
        password=password,
    )

    session_name = f"{os.getenv('AGA_SESSION_NAME_PREFIX', 'sn-research-integrity')}-{int(time.time())}"
    gds = sessions.get_or_create(
        session_name=session_name,
        memory=memory,
        db_connection=db_connection,
        ttl=timedelta(seconds=ttl_seconds),
        timeout=600,
        show_progress=True,
    )

    try:
        gds.verify_connectivity()
        gds.set_database(database)

        gds.run_cypher("MATCH ()-[r:HAS_ORCID]->() SET r.weight = 10.0")
        gds.run_cypher("MATCH ()-[r:HAS_EMAIL]->() SET r.weight = 5.0")
        gds.run_cypher("MATCH ()-[r:AFFILIATED_WITH]->() SET r.weight = 2.0")
        gds.run_cypher("MATCH ()-[r:AUTHORED]->() SET r.weight = 1.0")

        gds.run_cypher("MATCH ()-[r:CO_CITATION]->() DELETE r")
        gds.run_cypher("""
            MATCH (r1:Researcher)-[:AUTHORED]->(p1:Paper)-[:CITES]->(p2:Paper)<-[:AUTHORED]-(r2:Researcher)
            WHERE r1 <> r2
            WITH r1, r2, count(*) AS citations
            MERGE (r1)-[c:CO_CITATION]->(r2)
            SET c.strength = citations
        """)

        wcc_graph = project_cypher_graph(
            gds,
            "springer-researcher-er",
            """
            CALL () {
                MATCH (source:Researcher)-[:HAS_ORCID|HAS_EMAIL]->(identifier)
                      <-[:HAS_ORCID|HAS_EMAIL]-(target:Researcher)
                WHERE source <> target
                RETURN source, target
            }
            RETURN gds.graph.project.remote(source, target)
            """,
        )
        gds.wcc.write(wcc_graph, write_property="entityId")

        similarity_graph = project_cypher_graph(
            gds,
            "springer-researcher-similarity",
            """
            CALL () {
                MATCH (source:Researcher)-[:HAS_ORCID|HAS_EMAIL|AFFILIATED_WITH|AUTHORED]->(shared)
                      <-[:HAS_ORCID|HAS_EMAIL|AFFILIATED_WITH|AUTHORED]-(target:Researcher)
                WHERE source <> target
                RETURN source, target
            }
            RETURN gds.graph.project.remote(source, target)
            """,
        )
        gds.fast_rp.mutate(
            similarity_graph,
            embedding_dimension=64,
            mutate_property="embedding",
            random_seed=42,
        )
        gds.knn.write(
            similarity_graph,
            node_properties=["embedding"],
            top_k=10,
            write_relationship_type="KNN_SIM",
            write_property="similarity",
        )

        gds.run_cypher("MATCH ()-[relationship:CO_CITATION]->() DELETE relationship")
        gds.run_cypher("""
            MATCH (researcher_a:Researcher)-[:AUTHORED]->(paper_a:Paper)-[:CITES]->
                  (paper_b:Paper)<-[:AUTHORED]-(researcher_b:Researcher)
            WHERE researcher_a <> researcher_b
            WITH researcher_a, researcher_b, count(*) AS citation_count
            MERGE (researcher_a)-[citation:CO_CITATION]->(researcher_b)
            SET citation.strength = citation_count
        """)
        citation_graph = project_cypher_graph(
            gds,
            "springer-citation-network",
            """
            MATCH (source:Researcher)-[citation:CO_CITATION]->(target:Researcher)
            RETURN gds.graph.project.remote(
                source,
                target,
                {relationshipProperties: {strength: citation.strength}}
            )
            """,
        )
        gds.louvain.write(
            citation_graph,
            relationship_weight_property="strength",
            write_property="communityId",
        )
        gds.page_rank.write(
            citation_graph,
            relationship_weight_property="strength",
            write_property="citationPageRank",
        )
        gds.betweenness.write(citation_graph, write_property="citationBetweenness")

        gds.run_cypher("""
            MATCH (r:Researcher)
            WHERE r.entityId IS NOT NULL
            WITH r.entityId AS eid, collect(r) AS researchers
            WHERE size(researchers) > 1
            MERGE (g:GoldenResearcher {entityId: eid})
            FOREACH (researcher IN researchers |
                MERGE (researcher)-[:SAME_AS]->(g)
            )
        """)

        print("AGA demo algorithms completed.")
    finally:
        for graph_name in [
            "springer-researcher-er",
            "springer-researcher-similarity",
            "springer-citation-network",
        ]:
            try:
                gds.graph.drop(graph_name, fail_if_missing=True)
            except Exception:
                pass
        try:
            gds.delete()
            print(f"Deleted AGA session: {session_name}")
        except Exception as exc:
            sessions.delete(session_name=session_name)
            print(f"Fallback deleted AGA session: {session_name}")


if __name__ == "__main__":
    main()
