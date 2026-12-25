"""Start the gevanni service with the optional server extra."""

from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(
    help="Run the gevanni REST and SSE service.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)


def _help(summary: str, examples: str, related: str, *, tips: str = "") -> str:
    return (
        f"{summary}\n\n"
        + (f"{tips}\n\n" if tips else "")
        + f"Examples:\n{examples}\n\nRelated:\n{related}"
    ).replace("[", r"\[")


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"gevanni {version('gevanni')}")
        raise typer.Exit()


@app.callback()
def main(
    show_version: Annotated[
        bool,
        typer.Option("--version", callback=_show_version, is_eager=True),
    ] = False,
) -> None:
    """Run the gevanni REST and SSE service."""


@app.command(
    help=_help(
        "Start the REST and SSE service in one process (requires the server extra).",
        "  gevanni serve\n"
        "  gevanni serve --root ./workspace --port 8716 --max-concurrency 8\n"
        "  gevanni serve --cache-dir /data/gevanni-cache",
        "  gev --help    Provider commands and job submission via the configured backend.",
        tips="Defaults: root ~/.gevanni, host 127.0.0.1, port 8716, at most 8 simultaneous "
        "tasks across all jobs. Input and result files expire 24 hours after writing. "
        "Provider credentials belong in this process's environment.\n"
        "Cannot write the root: omit --root for ~/.gevanni or choose a writable directory. "
        "Missing server dependencies: install 'gevanni[server]'.\n"
        "Corporate TLS issues: provider API requests use the OS certificate store. Ask your "
        "administrator to install the corporate root certificate there. To install through the "
        "same network, use `uv --system-certs tool install 'gevanni[server,media]'`.\n"
        "Keep this process running while clients use the API. Ctrl-C stops the service. "
        "Provider work may continue after the service stops.",
    )
)
def serve(
    root: Annotated[
        Path | None,
        typer.Option("--root", help="Service working directory (default: ~/.gevanni)"),
    ] = None,
    host: Annotated[
        str, typer.Option("--host", help="Listening address for the REST and SSE service.")
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option(
            "--port",
            min=1,
            max=65535,
            help="Listening TCP port; match the client's --server or GEVANNI_SERVER_URL.",
        ),
    ] = 8716,
    max_concurrency: Annotated[
        int,
        typer.Option(
            "--max-concurrency",
            min=1,
            help="Maximum simultaneous tasks across all jobs, also subject to each job's limit.",
        ),
    ] = 8,
    cache_dir: Annotated[
        Path | None,
        typer.Option(
            "--cache-dir",
            help="Input and artifact cache directory (default: <root>/cache). "
            "Only one server can use a cache directory at a time.",
        ),
    ] = None,
    cache_max_bytes: Annotated[
        int | None,
        typer.Option("--cache-max-bytes", min=1, help="Cache capacity in bytes (default: 10 GiB)."),
    ] = None,
) -> None:
    """Start the REST and SSE service with the optional server extra."""
    try:
        from gevanni.server import serve as run_server

        run_server(
            root if root is not None else Path.home() / ".gevanni",
            host=host,
            port=port,
            max_concurrency=max_concurrency,
            cache_dir=cache_dir,
            cache_max_bytes=cache_max_bytes,
        )
    except ModuleNotFoundError as error:
        if (error.name or "").split(".")[0] not in {
            "fastapi",
            "starlette",
            "uvicorn",
            "python_multipart",
            "multipart",
        }:
            raise
        typer.echo("gevanni serve requires the server extra: install gevanni[server]", err=True)
        raise typer.Exit(1) from None
