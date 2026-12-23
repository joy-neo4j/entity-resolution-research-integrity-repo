# Public AuraDB and Aura Graph Analytics POC Troubleshooting Skill

## Skill Name
`aura-gds-troubleshooting`

## Purpose
Use this skill when:
- Running entity resolution or GDS workflows across public AuraDB and Aura Graph Analytics sessions
- Debugging backend-specific failures (TLS/OAuth, Arrow Flight, projection errors)
- Diagnosing public AuraDB Bolt and Aura Graph Analytics API connectivity
- Configuring version-compatible GDS client code for mixed environments
- Setting up Linux Docker workarounds for Windows TLS issues

## Key Learnings

### 1) POC backend behavior
- **AuraDB**: Public Bolt endpoint for transactional loads and Cypher queries.
- **Aura Graph Analytics (auradb-ga)**: Ephemeral attached session for graph algorithms and write-back.

### 2) Common failure signatures and their meaning

| Error | Root Cause | Mitigation |
|-------|-----------|-----------|
| `SSLEOFError` / `oauth/token` / `api.neo4j.io` errors | Environment TLS trust or network handshake issue | Verify CA bundle and network/DNS/egress; keep certificate verification enabled; do not use `gds_ssl_fix.py` |
| `FlightInternalError: Could not finish writing before closing` | Arrow/Flight transport issue after session creation, typically at projection stage | Refactor to remote query projections; use string-based `gds.graph.project.remote(...)` |
| `TypeError: unhashable type: 'dict'` during projection | Job progress tracking expects hashable types; dict job_id breaks GraphDataScience client | Apply progress-store monkey patch; use version-compatible client signatures |
| `Type mismatch for parameter query expected String but was List<String>` | Remote projection mode requires query string (not native list/dict projections) | Switch to `gds.graph.project.remote("MATCH ... RETURN ...")` pattern |
| `Could not find nodeLabels ... Available labels are __ALL__` | Remote-projected graphs expose `__ALL__` only; explicit filters fail | Remove `nodeLabels=['Researcher']` for remote projections; use `__ALL__` |
| `Link prediction procedure referenced` | Not part of this Springer demo scope | Remove or leave link prediction disabled; use WCC, KNN, Louvain, PageRank and betweenness only |

### 3) Reliable execution strategy

**For Windows environments with TLS/OAuth failures:**
1. Use Linux Docker runner: `bash scripts/run_gds_linux_docker.sh`
2. Or `bash scripts/run_full_pipeline_linux_docker.sh` for complete pipeline

**For Aura Graph Analytics session workflows:**
1. Use the graphdatascience 2.x attached-session API.
2. Remote-project only the required subgraph and estimate session memory before creation.
3. Set an explicit TTL and delete the session in a finally block.
4. Keep TLS certificate verification enabled.

**For production reliability:**
1. Use AuraDB plus AGA as the only POC demo path.
2. Keep the POC on public AuraDB plus Aura Graph Analytics only.
3. Do not run link prediction or persistent model workflows.

### 4) Version compatibility guidance

**graphdatascience API differences:**
- `AuraAPICredentials` may require `project_id` (newer) or `tenant_id` (older v1.14)
- `get_or_create()` may or may not support `arrow_client_options` parameter
- `session.run()` return types differ (dict vs object); use runtime type checks

**Recommended pattern for mixed environments:**
```python
try:
    session = GdsSession.get_or_create(
        api_credentials=credentials,
        arrow_client_options=arrow_options  # May not exist in v1.14
    )
except TypeError:
    # v1.14 fallback
    session = GdsSession.get_or_create(api_credentials=credentials)
```

**Linux Docker approach:**
- Use Python 3.12 isolated venv to avoid Windows OpenSSL/pyarrow issues
- Pinned `graphdatascience==1.14` is stable; `1.20+` may have newer API shapes

### 5) File locations in this repository

| File | Purpose |
|------|---------|
| `scripts/run_gds.py` | POC GDS runner; supports the public `auradb-ga` target and version-compatible session creation |
| `scripts/run_gds_linux_docker.sh` | One-command Linux Docker wrapper for GDS execution (bypasses Windows TLS) |
| `scripts/run_full_pipeline_linux_docker.sh` | One-command Linux Docker for complete pipeline (schema → load → ER → GDS) |
| `scripts/run_full_aura_pipeline.py` | POC pipeline orchestrator using AuraDB plus Aura Graph Analytics only |
| `gds_ssl_fix.py` | Deprecated safe module that raises an error instead of disabling certificate verification |
| `cypher/04_gds_workflows.cypher` | POC GDS workflow script using AuraDB attached-session projections |
| `.github/skills/aura-gds-troubleshooting/SKILL.md` | This skill document |

## Operational Checklist

- [ ] **Pre-execution**: Validate required env vars (`AURA_DB_URI`, `AURA_DB_USERNAME`, `AURA_DB_PASSWORD`, `AURA_CLIENT_ID`, `AURA_CLIENT_SECRET` for auradb-ga)
- [ ] **Backend selection**:
  - For GDS on Windows with TLS issues: Use `bash scripts/run_gds_linux_docker.sh --target auradb-ga`
  - Keep execution on the public `auradb-ga` target for this POC
  - For full pipeline: Use `bash scripts/run_full_pipeline_linux_docker.sh`
- [ ] **Error recovery**:
  - If auradb-ga fails on TLS/OAuth: stop and diagnose public DNS, CA trust and API credentials
  - If auradb-ga fails on Arrow projection: verify network/DNS/TLS and projection syntax, then retry with a smaller estimated graph
- [ ] **Verification**:
  - Check final graph outputs exist: `entityId`, `communityId`, citation metrics
  - Confirm GDS algorithm results match expected shapes regardless of backend
- [ ] **Troubleshooting**:
  - See "Common failure signatures" table above for diagnosis and mitigation

## Example: Running GDS on AuraDB Graph Analytics (Windows with TLS workaround)

```bash
# Option 1: Linux Docker one-liner (recommended for Windows)
bash scripts/run_gds_linux_docker.sh --target auradb-ga --file cypher/04_gds_workflows.cypher

# Option 2: Direct Python (if TLS is resolved)
python scripts/run_gds.py --target auradb-ga --file cypher/04_gds_workflows.cypher

# Option 3: Full POC pipeline
bash scripts/run_full_pipeline_linux_docker.sh --gds-target auradb-ga --data-dir data --reset
```


## References
- Neo4j Aura documentation: https://neo4j.com/cloud/platform/aura/
- GraphDataScience documentation: https://neo4j.com/docs/graph-data-science/current/
- PyArrow/Flight troubleshooting: https://arrow.apache.org/docs/python/
