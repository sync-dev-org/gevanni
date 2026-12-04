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


@pytest.mark.req("SP-GEVANNI-107")
@pytest.mark.req("SP-GEVANNI-139")
def test_serve_passes_the_store_option_and_uses_saved_settings_when_omitted(tmp_path, monkeypatch):
    """CLI restarts choose the saved store unless an explicit store option takes precedence."""
    import uvicorn
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from gevanni.cli import create_app as cli_app

    saved, explicit = tmp_path / "saved", tmp_path / "explicit"
    choices = []

    def run(app, **options):
        with TestClient(app) as client:
            settings = client.get("/api/settings")
            assert settings.status_code == 200
            choices.append(settings.json()["store_dir"])
            if len(choices) == 1:
                assert (
                    client.put("/api/settings", json={"store_dir": str(saved)}).status_code == 200
                )

    monkeypatch.setattr(uvicorn, "run", run)
    for options in ([], [], ["--store-dir", str(explicit)]):
        result = CliRunner().invoke(cli_app(), ["serve", "--root", str(tmp_path), *options])
        assert result.exit_code == 0, (result.output, result.exception)
    assert choices == [
        {"saved": None, "active": str(tmp_path / "store"), "source": "default"},
        {"saved": str(saved), "active": str(saved), "source": "settings"},
        {"saved": str(saved), "active": str(explicit), "source": "option"},
    ]
