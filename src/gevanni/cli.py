"""Provider subcommands implemented by the REST service's HTTP client."""

from pathlib import Path
from typing import Annotated

import typer

from gevanni._service_cli import command as service_command
from gevanni.core import Provider, ProviderRegistry, default_registry

ConfigPath = Annotated[
    Path, typer.Option("--config", "-c", exists=True, dir_okay=False, readable=True)
]
JobId = Annotated[str, typer.Option("--job-id", help="Job ID accepted by the gevanni service")]
Server = Annotated[
    str | None,
    typer.Option(
        "--server", help="Service URL (GEVANNI_SERVER_URL; default: http://127.0.0.1:8716)"
    ),
]


def _provider_app(provider_type: type[Provider]) -> typer.Typer:
    commands = typer.Typer(no_args_is_help=True)

    @commands.command()
    def run(
        config: ConfigPath,
        iterations: Annotated[int | None, typer.Option("--iterations", "-n", min=1)] = None,
        max_concurrency: Annotated[int | None, typer.Option("--max-concurrency", min=1)] = None,
        server: Server = None,
    ) -> None:
        """Submit a job to the service and wait for its saved results."""
        service_command(
            provider_type.name,
            "run",
            server=server,
            config=config,
            iterations=iterations,
            max_concurrency=max_concurrency,
        )

    @commands.command()
    def fetch(job_id: JobId, server: Server = None) -> None:
        """Retrieve a service job using its acceptance ID."""
        service_command(provider_type.name, "fetch", server=server, job_id=job_id)

    @commands.command()
    def cancel(job_id: JobId, server: Server = None) -> None:
        """Cancel a service job using its acceptance ID."""
        service_command(provider_type.name, "cancel", server=server, job_id=job_id)

    @commands.command()
    def retry(job_id: JobId, server: Server = None) -> None:
        """Retry unfinished tasks of an existing service job."""
        service_command(provider_type.name, "retry", server=server, job_id=job_id)

    @commands.command()
    def export(
        job_id: JobId,
        directory: Annotated[
            str,
            typer.Option(
                "--directory", help="Directory relative to the service root, on the server"
            ),
        ],
        server: Server = None,
    ) -> None:
        """Copy a job's stored artifacts to a directory on the service host."""
        service_command(
            provider_type.name, "export", server=server, job_id=job_id, directory=directory
        )

    @commands.command()
    def download(
        job_id: JobId,
        task: Annotated[int, typer.Option("--task", min=1)],
        artifact: Annotated[int, typer.Option("--artifact", min=1)],
        output: Annotated[Path, typer.Option("--output", dir_okay=False)],
        server: Server = None,
    ) -> None:
        """Download one task artifact to a new local file."""
        service_command(
            provider_type.name,
            "download",
            server=server,
            job_id=job_id,
            destination=output,
            task_number=task,
            artifact_number=artifact,
        )

    @commands.command()
    def validate(config: ConfigPath, server: Server = None) -> None:
        """Validate the job using the service's root and input store."""
        service_command(provider_type.name, "validate", server=server, config=config)

    if provider_type.name == "fal":

        @commands.command()
        def upload(files: list[Path], server: Server = None) -> None:
            """Send local files to the service and print each successful path and CDN URL as TSV."""
            service_command(provider_type.name, "upload", server=server, files=files)

    elif provider_type.name == "topaz":

        @commands.command()
        def estimate(config: ConfigPath, server: Server = None) -> None:
            """Estimate the cost of an image or non-express video job through the service."""
            service_command(provider_type.name, "estimate", server=server, config=config)

        @commands.command()
        def credits(server: Server = None) -> None:
            """Return the account's credit balance through the service."""
            service_command(provider_type.name, "credits", server=server)

    return commands


def create_app(
    *,
    registry: ProviderRegistry | None = None,
) -> typer.Typer:
    app = typer.Typer(
        help="Generate and save media from JSON jobs.",
        no_args_is_help=True,
        pretty_exceptions_enable=False,
    )

    @app.command()
    def serve(
        root: Annotated[
            Path | None,
            typer.Option("--root", help="Service working directory (default: ~/.gevanni)"),
        ] = None,
        host: Annotated[str, typer.Option("--host", help="Listening address")] = "127.0.0.1",
        port: Annotated[int, typer.Option("--port", min=1, max=65535)] = 8716,
        max_concurrency: Annotated[
            int, typer.Option("--max-concurrency", min=1, help="Service generation limit")
        ] = 8,
        store_dir: Annotated[
            Path | None,
            typer.Option(
                "--store-dir",
                help="Artifact and input store directory (default: saved setting or <root>/store)",
            ),
        ] = None,
        open_browser: Annotated[
            bool, typer.Option("--open", help="Open the Playground in the default browser")
        ] = False,
    ) -> None:
        """Start the Playground and REST API with the optional server extra."""
        try:
            from gevanni.server import serve as run_server

            run_server(
                root if root is not None else Path.home() / ".gevanni",
                host=host,
                port=port,
                max_concurrency=max_concurrency,
                store_dir=store_dir,
                open_browser=open_browser,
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
            typer.echo("gev serve requires the server extra: install gevanni[server]", err=True)
            raise typer.Exit(1) from None

    for provider in (registry or default_registry()).all():
        app.add_typer(_provider_app(provider), name=provider.name)
    return app


app = create_app()
