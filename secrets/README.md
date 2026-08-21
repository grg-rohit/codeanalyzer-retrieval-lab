# Local secrets for docker-compose.prod.yml

`docker-compose.prod.yml` reads secrets from files in this directory (see
its `secrets:` block). Every `*.txt` file here is git-ignored — only this
README is tracked.

Create them before running the production compose file:

```bash
mkdir -p secrets
openssl rand -hex 32 > secrets/secret_key.txt
openssl rand -base64 24 > secrets/postgres_password.txt
openssl rand -base64 24 > secrets/neo4j_password.txt
echo -n "" > secrets/openrouter_api_key.txt   # leave empty to disable hosted LLM
```

Then bring up the stack:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

`NEO4J_AUTH` (the neo4j container's own admin credential, distinct from
`neo4j_password.txt` which is what CodeAnalyzer's own `NEO4J_PASSWORD`
setting uses to connect) is not part of this secrets mechanism — the
official neo4j image has no `_FILE`-suffix convention for it, so it stays a
plaintext env var sourced from `.env`, same as the base
`docker-compose.yml`. Keep the two in sync manually.

On a Docker Swarm or Kubernetes deployment, replace the `file:`-backed
secrets in `docker-compose.prod.yml` with `external: true` and provision
them via `docker secret create` / your orchestrator's native secret store
instead of files on disk.
