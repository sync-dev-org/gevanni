"""CLI capacity and cache options passed to the standard service."""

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
    """The command passes just a positive integer limit to the standard server."""
    from typer.testing import CliRunner

    from gevanni.cli import app as cli_app

    passed = []
    monkeypatch.setattr("gevanni.server.serve", lambda root, **kw: passed.append(kw))
    result = CliRunner().invoke(cli_app, ["serve", "--root", str(tmp_path), *options])
    assert (result.exit_code == 0) is success, result.output
    if success:
        assert passed[0]["max_concurrency"] == limit
    else:
        assert passed == []


@pytest.mark.req("SP-GEVANNI-177")
@pytest.mark.req("SP-GEVANNI-180")
def test_serve_passes_cache_directory_and_capacity_to_the_standard_server(tmp_path, monkeypatch):
    """The configured directory holds the cached input and the byte limit rejects another file."""
    import uvicorn
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from gevanni.cli import app as cli_app

    directory = tmp_path / "explicit"
    root = tmp_path / "root"

    def run(app, **options):
        with TestClient(app) as client:
            received = client.post("/api/uploads", files={"file": ("a", b"1234")})
            assert received.status_code == 201
            key = received.json()["input"]["cache_id"]
            assert (directory / key / key).read_bytes() == b"1234"
            refused = client.post("/api/uploads", files={"file": ("b", b"5")})
            assert refused.status_code == 507

    monkeypatch.setattr(uvicorn, "run", run)
    result = CliRunner().invoke(
        cli_app,
        ["serve", "--root", str(root), "--cache-dir", str(directory), "--cache-max-bytes", "4"],
    )
    assert result.exit_code == 0, (result.output, result.exception)
    assert not (root / "cache").exists()
