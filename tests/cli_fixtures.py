"""Supply the public gev command and a local backend to integration tests."""

import os
import subprocess
from pathlib import Path
from sysconfig import get_path

import pytest
import typer


def _installed_cli():
    app = typer.Typer(
        add_completion=False,
        context_settings={
            "ignore_unknown_options": True,
            "allow_extra_args": True,
            "help_option_names": [],
        },
    )

    @app.command()
    def forward(context: typer.Context):
        executable = "gev.exe" if os.name == "nt" else "gev"
        command = Path(get_path("scripts")) / executable
        result = subprocess.run(
            [str(command), *context.args], capture_output=True, text=True, timeout=90
        )
        typer.echo(result.stdout, nl=False)
        typer.echo(result.stderr, nl=False, err=True)
        raise typer.Exit(result.returncode)

    return app


@pytest.fixture
def create_cli(cli_service, monkeypatch, tmp_path):
    """Use the CLI through a live service with only provider HTTP replaced."""
    monkeypatch.chdir(tmp_path)
    current = None

    def create(*, registry=None, transport=None, **service_options):
        nonlocal current
        service = cli_service(registry=registry, transport=transport, **service_options)
        current = service
        monkeypatch.setenv("GEVANNI_SERVER_URL", service.url)
        return _installed_cli()

    create.service = lambda: current

    return create
