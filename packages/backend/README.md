# CodeAnalyzer — Backend

Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2 · Alembic

## Development

```bash
# From the repo root
docker compose up api worker
# or run locally (requires Python 3.12 and all services running)
pip install -e ".[dev,parsing,embeddings,export]"
uvicorn codeanalyzer.main:app --reload
```

## Tests

```bash
docker compose run --rm api pytest
```

## Lint / typecheck

```bash
docker compose run --rm api ruff check .
docker compose run --rm api mypy src/
```
