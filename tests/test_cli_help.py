"""Offline help for the standalone client."""

from importlib.metadata import version

import pytest
from gevanni_cli.cli import main


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize(
    "arguments,expected",
    [
        ([], ("gev providers", "GEVANNI_SERVER_URL")),
        (["providers"], ("backend", "--server")),
        (["new-provider"], ("validate", "models", "run", "fetch", "download")),
        (["fal"], ("upload", "upload-input")),
        (["topaz"], ("estimate", "credits")),
        (["new-provider", "run"], ("Example", "--config", "--iterations", "--out", "--server")),
        (["new-provider", "download"], ("Example", "--task", "--artifact", "--output")),
        (["new-provider", "delete"], ("Example", "Related", "--job-id", "cancel", "wait")),
    ],
)
def test_help_exposes_commands_options_and_recovery_without_a_backend(arguments, expected, capsys):
    """Help describes the commands for any provider and explains how to connect."""
    with pytest.raises(SystemExit, match="0"):
        main([*arguments, "--help"])
    output = capsys.readouterr().out
    for text in expected:
        assert text in output


@pytest.mark.req("SP-GEVANNI-23")
def test_version_reports_installed_cli_distribution_version_without_a_backend(capsys):
    """The version comes from the standalone CLI wheel."""
    with pytest.raises(SystemExit, match="0"):
        main(["--version"])
    assert capsys.readouterr().out.strip() == f"gev {version('gevanni-cli')}"
