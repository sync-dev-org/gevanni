"""CLI factories belonging to gevanni.cli and using the live service fixtures."""

import pytest


@pytest.fixture
def create_cli(cli_service, recover_cli, monkeypatch, tmp_path):
    """Use the CLI through a live service with only provider HTTP replaced."""
    from gevanni.cli import create_app

    monkeypatch.chdir(tmp_path)
    current = None

    def create(*, registry=None, transport=None, **service_options):
        nonlocal current
        service = cli_service(registry=registry, transport=transport, **service_options)
        current = service
        monkeypatch.setenv("GEVANNI_SERVER_URL", service.url)
        return create_app(registry=registry)

    def recover(provider, config, request_id):
        return recover_cli(current, provider, config, request_id)

    create.recover = recover
    create.service = lambda: current

    return create
