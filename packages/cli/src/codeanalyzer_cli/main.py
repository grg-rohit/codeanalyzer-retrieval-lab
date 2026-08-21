"""CodeAnalyzer CLI — entry point.

Commands registered here (Phase 0):
  codeanalyzer version   — print version and runtime mode
  codeanalyzer health    — query /health and display results

Commands added in later phases:
  codeanalyzer scan      — Phase 1
  codeanalyzer parse     — Phase 2
  codeanalyzer graph     — Phase 3
  codeanalyzer embed     — Phase 4
  codeanalyzer chat      — Phase 5
  codeanalyzer review    — Phase 5
  codeanalyzer login     — Phase 7
  codeanalyzer logout    — Phase 7
  codeanalyzer sync      — Phase 8
  codeanalyzer export    — Phase 9
"""

from __future__ import annotations


import httpx
import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="codeanalyzer",
    help="Offline-first hybrid code intelligence platform.",
    no_args_is_help=True,
    add_completion=True,
)

console = Console()
err_console = Console(stderr=True, style="bold red")

# ── Version ───────────────────────────────────────────────────────────────────


@app.command()
def version() -> None:
    """Print the installed version and current runtime mode."""
    try:
        from codeanalyzer import __version__
        from codeanalyzer.config import get_settings

        settings = get_settings()
        console.print(f"[bold]codeanalyzer[/bold] v{__version__}")
        console.print(f"Runtime mode: [cyan]{settings.runtime_mode.value}[/cyan]")
        console.print(
            f"API URL:      [cyan]http://{settings.api_host}:{settings.api_port}[/cyan]"
        )
    except Exception as exc:
        err_console.print(f"Error reading settings: {exc}")
        raise typer.Exit(code=1) from exc


# ── Health ────────────────────────────────────────────────────────────────────


@app.command()
def health(
    api_url: str = typer.Option(
        "http://localhost:8000",
        "--api-url",
        envvar="CODEANALYZER_API_URL",
        help="Base URL of the CodeAnalyzer API.",
    ),
) -> None:
    """Query the /health endpoint and display a service status table."""
    import asyncio

    async def _check() -> None:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{api_url}/health")
            data = resp.json()
        except httpx.ConnectError:
            err_console.print(f"Cannot reach API at {api_url}. Is the stack running?")
            raise typer.Exit(code=1)
        except Exception as exc:
            err_console.print(f"Health check failed: {exc}")
            raise typer.Exit(code=1)

        overall = data.get("status", "unknown")
        mode = data.get("mode", "unknown")
        ver = data.get("version", "")

        status_color = {"ok": "green", "degraded": "yellow", "unavailable": "red"}.get(
            overall, "white"
        )
        console.print(
            f"\n[bold]CodeAnalyzer[/bold] v{ver}  "
            f"mode=[cyan]{mode}[/cyan]  "
            f"status=[{status_color}]{overall}[/{status_color}]\n"
        )

        table = Table(
            title="Service Health", show_header=True, header_style="bold magenta"
        )
        table.add_column("Service", style="bold")
        table.add_column("Status")
        table.add_column("Latency (ms)", justify="right")
        table.add_column("Detail")

        for svc in data.get("services", []):
            svc_status = svc.get("status", "unknown")
            color = {"ok": "green", "degraded": "yellow", "unavailable": "red"}.get(
                svc_status, "white"
            )
            latency = str(svc.get("latency_ms") or "—")
            table.add_row(
                svc.get("name", ""),
                f"[{color}]{svc_status}[/{color}]",
                latency,
                svc.get("detail", ""),
            )

        console.print(table)
        console.print()

        if overall not in ("ok", "degraded"):
            raise typer.Exit(code=1)

    asyncio.run(_check())


# ── Graph ─────────────────────────────────────────────────────────────────────

graph_app = typer.Typer(help="Graph store commands.")
app.add_typer(graph_app, name="graph")


@graph_app.command("build")
def graph_build(
    path: str = typer.Argument(..., help="Path to the repository root."),
    branch: str = typer.Option("main", "--branch", "-b"),
    commit: str = typer.Option("", "--commit", "-c"),
    db: str = typer.Option("", "--db", help="Override SQLite path."),
    skip_scan: bool = typer.Option(False, "--skip-scan"),
    skip_parse: bool = typer.Option(False, "--skip-parse"),
) -> None:
    """Run scan + parse + graph population in one shot."""
    import asyncio
    from pathlib import Path as _Path
    from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

    async def _run() -> None:
        if db:
            import os
            os.environ["SQLITE_PATH"] = db
            from codeanalyzer.config import get_settings
            get_settings.cache_clear()  # type: ignore[attr-defined]
            from codeanalyzer.db.session import reset_engine
            reset_engine(db)

        from codeanalyzer.graph.build_service import build_graph
        from codeanalyzer.graph.factory import get_graph_store
        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

        repo_path = _Path(path)
        if not repo_path.is_dir():
            err_console.print(f"[red]Error:[/red] '{path}' is not a directory.")
            raise typer.Exit(code=1)

        meta_store = SQLiteMetadataStore()
        graph_store = get_graph_store(force_sqlite=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task(f"Building graph for [cyan]{repo_path.name}[/cyan]...", total=None)
            stats = await build_graph(
                repo_path, meta_store, graph_store,
                branch=branch, commit_hash=commit,
                skip_scan=skip_scan, skip_parse=skip_parse,
            )

        table = Table(title=f"Graph build — {repo_path.name}", header_style="bold magenta")
        table.add_column("Metric")
        table.add_column("Count", justify="right")
        for label, val in [
            ("Files scanned",   stats.files_scanned),
            ("Files parsed",    stats.files_parsed),
            ("Nodes upserted",  stats.nodes_upserted),
            ("Edges upserted",  stats.edges_upserted),
            ("Edges unresolved (external refs)", stats.edges_unresolved),
            ("Errors",          stats.errors),
        ]:
            color = "red" if label == "Errors" and val else "default"
            table.add_row(label, f"[{color}]{val}[/{color}]")
        console.print()
        console.print(table)
        console.print(f"\n[dim]Repository ID:[/dim] {stats.repository_id}")

    asyncio.run(_run())


# ── Embed ─────────────────────────────────────────────────────────────────────

@app.command()
def embed(
    path: str = typer.Argument(..., help="Path to the repository root to embed."),
    branch: str = typer.Option("main", "--branch", "-b"),
    db: str = typer.Option("", "--db", help="Override SQLite path."),
    batch: int = typer.Option(32, "--batch", help="Embedding batch size."),
) -> None:
    """Embed source files and upsert vectors into Qdrant."""
    import asyncio
    from pathlib import Path as _Path
    from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

    async def _run() -> None:
        if db:
            import os
            os.environ["SQLITE_PATH"] = db
            from codeanalyzer.config import get_settings
            get_settings.cache_clear()  # type: ignore[attr-defined]
            from codeanalyzer.db.session import reset_engine
            reset_engine(db)

        from codeanalyzer.embeddings.factory import get_embedding_provider
        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore
        from codeanalyzer.vector.embed_service import embed_repository
        from codeanalyzer.vector.qdrant_store import QdrantVectorStore

        repo_path = _Path(path)
        if not repo_path.is_dir():
            err_console.print(f"[red]Error:[/red] '{path}' is not a directory.")
            raise typer.Exit(code=1)

        meta_store = SQLiteMetadataStore()
        vector_store = QdrantVectorStore()
        embedder = get_embedding_provider(force_local=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task(f"Embedding [cyan]{repo_path.name}[/cyan]...", total=None)
            stats = await embed_repository(
                repo_path, meta_store, vector_store, embedder,
                branch=branch, batch_size=batch,
            )

        tbl = Table(title=f"Embed results — {repo_path.name}", header_style="bold magenta")
        tbl.add_column("Metric")
        tbl.add_column("Count", justify="right")
        for label, val in [
            ("Files embedded",            stats.files_embedded),
            ("Chunks total",              stats.chunks_total),
            ("Vectors upserted",          stats.vectors_upserted),
            ("Unchanged (skipped)",       stats.files_skipped_unchanged),
            ("Secret files skipped",      stats.files_skipped_secret),
            ("Unsupported (skipped)",     stats.files_skipped_unsupported),
            ("Errors",                    stats.errors),
        ]:
            color = "red" if label == "Errors" and val else "default"
            tbl.add_row(label, f"[{color}]{val}[/{color}]")
        console.print()
        console.print(tbl)
        console.print(f"\n[dim]Collection:[/dim] {stats.collection}")

    asyncio.run(_run())


# ── Parse ────────────────────────────────────────────────────────────────────

@app.command()
def parse(
    path: str = typer.Argument(..., help="Path to the repository root to parse."),
    branch: str = typer.Option("main", "--branch", "-b"),
    commit: str = typer.Option("", "--commit", "-c"),
    db: str = typer.Option("", "--db", help="Override SQLite path."),
) -> None:
    """Parse source files and persist structural entities + relationships."""
    import asyncio
    from pathlib import Path as _Path
    from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

    async def _run() -> None:
        if db:
            import os
            os.environ["SQLITE_PATH"] = db
            from codeanalyzer.config import get_settings
            get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.db.session import reset_engine
        if db:
            reset_engine(db)

        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore
        from codeanalyzer.parsers.parse_service import parse_repository

        store = SQLiteMetadataStore()
        repo_path = _Path(path)
        if not repo_path.is_dir():
            err_console.print(f"[red]Error:[/red] '{path}' is not a directory.")
            raise typer.Exit(code=1)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task(f"Parsing [cyan]{repo_path.name}[/cyan]...", total=None)
            stats = await parse_repository(repo_path, store, branch=branch, commit_hash=commit)

        table = Table(title=f"Parse results — {repo_path.name}", header_style="bold magenta")
        table.add_column("Metric")
        table.add_column("Count", justify="right")
        for label, val in [
            ("Files parsed",              stats.files_parsed),
            ("Entities upserted",         stats.entities_upserted),
            ("Relationships upserted",    stats.relationships_upserted),
            ("Unchanged (skipped)",       stats.files_skipped_unchanged),
            ("Secret files skipped",      stats.files_skipped_secret),
            ("Unsupported (skipped)",     stats.files_skipped_unsupported),
            ("Errors",                    stats.errors),
        ]:
            color = "red" if label == "Errors" and val else "default"
            table.add_row(label, f"[{color}]{val}[/{color}]")
        console.print()
        console.print(table)

    asyncio.run(_run())


# ── Chat ──────────────────────────────────────────────────────────────────────

@app.command()
def chat(
    repo: str = typer.Option("", "--repo", "-r", help="Repository ID to scope search."),
    model: str = typer.Option("", "--model", "-m", help="Override LLM model name."),
    top_k: int = typer.Option(8, "--top-k", help="Number of context chunks to retrieve."),
    db: str = typer.Option("", "--db", help="Override SQLite path."),
) -> None:
    """Interactive code Q&A with RAG context (streams from local LLM)."""
    import asyncio
    from rich.live import Live
    from rich.markdown import Markdown

    if db:
        import os
        os.environ["SQLITE_PATH"] = db
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]

    console.print("[bold cyan]CodeAnalyzer Chat[/bold cyan] — type [dim]exit[/dim] to quit\n")

    async def _ask(question: str) -> None:
        from codeanalyzer.embeddings.factory import get_embedding_provider
        from codeanalyzer.llm.factory import get_llm_provider
        from codeanalyzer.rag.pipeline import stream_rag
        from codeanalyzer.vector.qdrant_store import QdrantVectorStore

        embedder = get_embedding_provider(force_local=True)
        vector_store = QdrantVectorStore()
        llm = get_llm_provider(force_local=True)

        answer_parts: list[str] = []
        with Live(Markdown(""), console=console, refresh_per_second=15) as live:
            async for chunk, sources in stream_rag(
                question, embedder, vector_store, llm,
                repository_id=repo or None,
                top_k=top_k,
                model=model or None,
            ):
                if sources is not None:
                    # Done — print cited sources
                    if sources:
                        console.print("\n[dim]Sources:[/dim]")
                        for s in sources[:5]:
                            console.print(
                                f"  [cyan]{s.entity_type}[/cyan] "
                                f"`{s.file_path}` L{s.start_line}–{s.end_line} "
                                f"[dim](score={round(s.score, 3)})[/dim]"
                            )
                else:
                    answer_parts.append(chunk)
                    live.update(Markdown("".join(answer_parts)))
        console.print()

    while True:
        try:
            question = console.input("[bold green]You>[/bold green] ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Goodbye.[/dim]")
            break
        if not question or question.lower() in ("exit", "quit", "q"):
            console.print("[dim]Goodbye.[/dim]")
            break
        asyncio.run(_ask(question))


# ── Review ────────────────────────────────────────────────────────────────────

@app.command()
def review(
    diff: str = typer.Option(
        ..., "--diff", "-d", help="Path to a unified diff file (or '-' for stdin)."
    ),
    repo: str = typer.Option("", "--repo", "-r", help="Repository ID for graph context."),
    model: str = typer.Option("", "--model", "-m", help="Override LLM model name."),
    db: str = typer.Option("", "--db", help="Override SQLite path."),
) -> None:
    """Review a unified diff and print a structured analysis."""
    import asyncio
    import sys
    from rich.panel import Panel

    if db:
        import os
        os.environ["SQLITE_PATH"] = db
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]

    if diff == "-":
        diff_text = sys.stdin.read()
    else:
        from pathlib import Path as _Path
        diff_path = _Path(diff)
        if not diff_path.is_file():
            err_console.print(f"[red]Error:[/red] '{diff}' is not a file.")
            raise typer.Exit(code=1)
        diff_text = diff_path.read_text(encoding="utf-8", errors="replace")

    if not diff_text.strip():
        err_console.print("Diff is empty.")
        raise typer.Exit(code=1)

    async def _run() -> None:
        from codeanalyzer.llm.factory import get_llm_provider
        from codeanalyzer.rag.pr_review import review_diff

        llm = get_llm_provider(force_local=True)
        result = await review_diff(
            diff_text, llm,
            repository_id=repo or None,
            model=model or None,
        )

        console.print(Panel(result.summary, title="Summary", border_style="cyan"))

        if result.risk_areas:
            console.print("\n[bold red]Risk areas[/bold red]")
            for r in result.risk_areas:
                console.print(f"  • {r}")

        if result.suggestions:
            console.print("\n[bold green]Suggestions[/bold green]")
            for s in result.suggestions:
                console.print(f"  • {s}")

        if result.changed_entities:
            console.print("\n[dim]Changed entities:[/dim] " +
                          ", ".join(f"`{e}`" for e in result.changed_entities[:10]))

        console.print(f"\n[dim]Model: {result.model}[/dim]")

    asyncio.run(_run())


# ── Scan ─────────────────────────────────────────────────────────────────────


@app.command()
def scan(
    path: str = typer.Argument(..., help="Path to the repository root to scan."),
    branch: str = typer.Option("main", "--branch", "-b", help="Branch name to record."),
    commit: str = typer.Option("", "--commit", "-c", help="Commit SHA to record."),
    db: str = typer.Option(
        "", "--db", help="Override SQLite path (default from settings)."
    ),
) -> None:
    """Scan a repository and persist file entities to the metadata store."""
    import asyncio
    from pathlib import Path as _Path

    from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

    async def _run() -> None:
        if db:
            import os

            os.environ["SQLITE_PATH"] = db
            from codeanalyzer.config import get_settings

            get_settings.cache_clear()  # type: ignore[attr-defined]

        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore
        from codeanalyzer.scanner.file_scanner import scan_repository

        store = SQLiteMetadataStore()
        repo_path = _Path(path)

        if not repo_path.is_dir():
            err_console.print(f"[red]Error:[/red] '{path}' is not a directory.")
            raise typer.Exit(code=1)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task(f"Scanning [cyan]{repo_path.name}[/cyan]...", total=None)
            stats = await scan_repository(
                repo_path, store, branch=branch, commit_hash=commit
            )

        table = Table(
            title=f"Scan results — {repo_path.name}",
            show_header=True,
            header_style="bold magenta",
        )
        table.add_column("Metric")
        table.add_column("Count", justify="right")

        rows = [
            ("Total files visited", stats.total_files),
            ("New files", stats.new_files),
            ("Updated files", stats.updated_files),
            ("Unchanged (skipped)", stats.skipped_unchanged),
            ("Secret files skipped", stats.skipped_secret),
            ("Binary files skipped", stats.skipped_binary),
            ("Errors", stats.errors),
        ]
        for label, count in rows:
            color = (
                "red"
                if label == "Errors" and count
                else "green"
                if label.startswith("New")
                else "default"
            )
            table.add_row(label, f"[{color}]{count}[/{color}]")

        console.print()
        console.print(table)
        console.print(f"\n[dim]Repository ID:[/dim] {stats.repository_id}")
        console.print(f"[dim]SQLite path:   [/dim] {db or 'from settings'}")

    asyncio.run(_run())


# ── Auth (Phase 7) ────────────────────────────────────────────────────────────

_KEYRING_SERVICE = "codeanalyzer"


@app.command()
def login(
    api_url: str = typer.Option(
        "http://localhost:8000",
        "--api-url",
        envvar="CODEANALYZER_API_URL",
        help="Base URL of the CodeAnalyzer API.",
    ),
    tenant: str = typer.Option(..., "--tenant", "-t", help="Tenant name."),
    username: str = typer.Option(..., "--username", "-u", help="Username."),
) -> None:
    """Log in via the device authorization flow and store tokens in the OS keyring.

    Prompts for a password to approve the device code (simulating the
    human-verification step of the flow) — in a real deployment this step
    happens in a browser, separate from the CLI process that started it.
    """
    import asyncio
    import time

    import keyring

    async def _run() -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                resp = await client.post(f"{api_url}/auth/device/code")
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                err_console.print(f"Could not start device login: {exc}")
                raise typer.Exit(code=1) from exc
            device = resp.json()

            console.print(
                f"\nGo to [cyan]{api_url}{device['verification_uri']}[/cyan] "
                f"and enter code [bold]{device['user_code']}[/bold]\n"
            )
            password = console.input("Password (to approve this device): ", password=True)

            verify_resp = await client.post(
                f"{api_url}/auth/device/verify",
                json={
                    "user_code": device["user_code"],
                    "tenant_name": tenant,
                    "username": username,
                    "password": password,
                },
            )
            if verify_resp.status_code != 200:
                err_console.print(f"Login failed: {verify_resp.json().get('detail', verify_resp.text)}")
                raise typer.Exit(code=1)

            deadline = time.monotonic() + device["expires_in"]
            interval = device.get("interval", 5)
            while time.monotonic() < deadline:
                token_resp = await client.post(
                    f"{api_url}/auth/device/token",
                    json={"device_code": device["device_code"]},
                )
                if token_resp.status_code == 200:
                    tokens = token_resp.json()
                    keyring.set_password(_KEYRING_SERVICE, "access_token", tokens["access_token"])
                    keyring.set_password(_KEYRING_SERVICE, "refresh_token", tokens["refresh_token"])
                    keyring.set_password(_KEYRING_SERVICE, "tenant_id", tokens["tenant_id"])
                    console.print(f"[green]Logged in[/green] — tenant {tokens['tenant_id']}")
                    return
                detail = token_resp.json().get("detail", "")
                if detail != "authorization_pending":
                    err_console.print(f"Login failed: {detail}")
                    raise typer.Exit(code=1)
                await asyncio.sleep(interval)

            err_console.print("Device code expired before approval completed.")
            raise typer.Exit(code=1)

    asyncio.run(_run())


@app.command()
def logout() -> None:
    """Remove stored credentials from the OS keyring."""
    import keyring
    from keyring.errors import PasswordDeleteError

    removed = False
    for key in ("access_token", "refresh_token", "tenant_id"):
        try:
            keyring.delete_password(_KEYRING_SERVICE, key)
            removed = True
        except PasswordDeleteError:
            pass

    if removed:
        console.print("[green]Logged out.[/green]")
    else:
        console.print("[dim]No stored credentials found.[/dim]")


# ── Sync (Phase 8) ────────────────────────────────────────────────────────────


@app.command()
def sync(
    path: str = typer.Argument(..., help="Path to the repository root (same path used to scan it)."),
    direction: str = typer.Option(
        "push", "--direction", "-d", help="push | pull | both"
    ),
    cloud_url: str = typer.Option(
        "", "--cloud-url", help="Override CLOUD_SYNC_URL for this run."
    ),
    db: str = typer.Option("", "--db", help="Override SQLite path."),
) -> None:
    """Push and/or pull an AES-256-GCM-encrypted graph delta to CLOUD_SYNC_URL."""
    import asyncio
    from pathlib import Path as _Path

    if direction not in ("push", "pull", "both"):
        err_console.print("[red]Error:[/red] --direction must be push, pull, or both.")
        raise typer.Exit(code=1)

    if db:
        import os
        os.environ["SQLITE_PATH"] = db
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]

    async def _run() -> None:
        from codeanalyzer.config import get_settings
        from codeanalyzer.metadata.factory import get_metadata_store
        from codeanalyzer.scanner.file_scanner import _repo_id
        from codeanalyzer.sync.cloud_sync import SyncDisabledError, pull_sync, push_sync

        settings = get_settings()
        url = cloud_url or settings.cloud_sync_url
        repo_path = _Path(path)
        if not repo_path.is_dir():
            err_console.print(f"[red]Error:[/red] '{path}' is not a directory.")
            raise typer.Exit(code=1)

        repository_id = _repo_id(repo_path)
        store = get_metadata_store()
        await store.initialize()

        try:
            if direction in ("push", "both"):
                push_result = await push_sync(
                    store, repository_id, secret_key=settings.secret_key, cloud_url=url
                )
                console.print(
                    f"[green]Pushed[/green] {push_result.entities_sent} entities, "
                    f"{push_result.relationships_sent} relationships "
                    f"({push_result.bytes_sent} encrypted bytes) for [cyan]{repository_id}[/cyan]"
                )

            if direction in ("pull", "both"):
                pull_result = await pull_sync(
                    store,
                    repository_id,
                    secret_key=settings.secret_key,
                    cloud_url=url,
                    conflict_log_path=settings.sync_conflict_log_path,
                )
                console.print(
                    f"[green]Pulled[/green] {pull_result.entities_applied} entities, "
                    f"{pull_result.relationships_applied} relationships applied"
                )
                if pull_result.conflicts:
                    console.print(
                        f"[yellow]{len(pull_result.conflicts)} conflict(s)[/yellow] "
                        f"resolved last-write-wins — logged to "
                        f"[dim]{settings.sync_conflict_log_path}[/dim]"
                    )
                    for c in pull_result.conflicts[:10]:
                        color = "yellow" if c.resolution == "kept_local" else "cyan"
                        console.print(
                            f"  [{color}]{c.resolution}[/{color}] {c.entity_type}/{c.entity_id}"
                        )
        except SyncDisabledError as exc:
            err_console.print(f"[red]Error:[/red] {exc}")
            raise typer.Exit(code=1) from exc

    asyncio.run(_run())


# ── Export (Phase 9) ──────────────────────────────────────────────────────────


@app.command()
def export(
    path: str = typer.Argument(..., help="Path to the repository root (same path used to build the graph)."),
    format: str = typer.Option("dot", "--format", "-f", help="dot | mermaid | png | svg"),
    diagram: str = typer.Option(
        "graph", "--diagram", help="graph | class | er (mermaid only)"
    ),
    out: str = typer.Option(..., "--out", "-o", help="Output file path."),
    db: str = typer.Option("", "--db", help="Override SQLite path."),
) -> None:
    """Export a repository's graph as Graphviz DOT/PNG/SVG or Mermaid markdown."""
    import asyncio
    from pathlib import Path as _Path

    if format not in ("dot", "mermaid", "png", "svg"):
        err_console.print("[red]Error:[/red] --format must be dot, mermaid, png, or svg.")
        raise typer.Exit(code=1)
    if diagram not in ("graph", "class", "er"):
        err_console.print("[red]Error:[/red] --diagram must be graph, class, or er.")
        raise typer.Exit(code=1)

    if db:
        import os
        os.environ["SQLITE_PATH"] = db
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]

    async def _run() -> None:
        from codeanalyzer.graph.factory import get_graph_store
        from codeanalyzer.scanner.file_scanner import _repo_id

        repo_path = _Path(path)
        if not repo_path.is_dir():
            err_console.print(f"[red]Error:[/red] '{path}' is not a directory.")
            raise typer.Exit(code=1)

        repository_id = _repo_id(repo_path)
        graph_store = get_graph_store(force_sqlite=bool(db))
        await graph_store.initialize()

        nodes = await graph_store.list_nodes(repository_id=repository_id, limit=10000)
        if not nodes:
            err_console.print(
                f"[red]Error:[/red] No graph data for {repository_id!r}. "
                "Run `codeanalyzer graph build` first."
            )
            raise typer.Exit(code=1)
        edges = await graph_store.list_edges(repository_id=repository_id, limit=50000)

        out_path = _Path(out)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if format == "dot":
            from codeanalyzer.export.graphviz_exporter import build_dot_source

            out_path.write_text(build_dot_source(nodes, edges, title=repo_path.name), encoding="utf-8")
        elif format in ("png", "svg"):
            from codeanalyzer.export.graphviz_exporter import build_dot_source, render_bytes

            dot = build_dot_source(nodes, edges, title=repo_path.name)
            try:
                image_bytes = render_bytes(dot, fmt=format)
            except Exception as exc:
                err_console.print(
                    f"[red]Error:[/red] Graphviz 'dot' executable unavailable: {exc}"
                )
                raise typer.Exit(code=1) from exc
            out_path.write_bytes(image_bytes)
        else:
            from codeanalyzer.export.mermaid_exporter import (
                export_class_diagram,
                export_er_diagram,
                export_flowchart,
            )

            if diagram == "class":
                mermaid = export_class_diagram(nodes, edges)
            elif diagram == "er":
                mermaid = export_er_diagram(nodes, edges)
            else:
                mermaid = export_flowchart(nodes, edges)
            out_path.write_text(mermaid, encoding="utf-8")

        console.print(
            f"[green]Exported[/green] {len(nodes)} nodes, {len(edges)} edges "
            f"([cyan]{format}[/cyan]) to [cyan]{out_path}[/cyan]"
        )

    asyncio.run(_run())


# ── Main ──────────────────────────────────────────────────────────────────────


def main() -> None:
    app()


if __name__ == "__main__":
    main()
