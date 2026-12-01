"""CLI capacity options passed to the service."""

import pytest


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize(
    "options,limit,success",
    [
        ([], 8, True),
        (["--max-concurrency", "2"], 2, True),
        (["--max-concurrency", "0"], None, False),
        (["--max-concurrency", "-1"], None, False),
        (["--max-concurrency", "1.5"], None, False),
    ],
)
def test_serve_accepts_positive_capacity_and_defaults_to_eight(
    tmp_path, monkeypatch, options, limit, success
):
    """The CLI passes an integer service limit and rejects nonpositive or fractional values."""
    import uvicorn
    from typer.testing import CliRunner

    from gevanni.cli import create_app as cli_app

    apps = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: apps.append(app))
    result = CliRunner().invoke(cli_app(), ["serve", "--root", str(tmp_path), *options])
    assert (result.exit_code == 0) is success, result.output
    if success:
        assert apps[0].state.max_concurrency == limit
    else:
        assert apps == []
