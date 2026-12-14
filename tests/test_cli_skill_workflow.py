"""The packaged Skill's instructions use options offered by gev."""

import json
import re
import shlex
from importlib.resources import files

import httpx
import pytest
from gevanni_cli.cli import _build_parser, _provider_parser, main

BUNDLE = files("gevanni_cli").joinpath("skills", "gevanni")


@pytest.mark.req("SP-GEVANNI-156")
def test_bundled_skill_commands_and_options_exist_in_the_cli():
    """Claude Code can use the packaged example commands with installed gev."""
    commands = []
    for directory in (BUNDLE, BUNDLE / "references"):
        for path in directory.iterdir():
            if path.name.endswith(".md"):
                text = path.read_text(encoding="utf-8")
                commands.extend(re.findall(r"`(gev [^`\n]+)`", text))
                for block in re.findall(r"```(?:bash|sh|powershell)\n(.*?)```", text, re.S):
                    commands.extend(line for line in block.splitlines() if line.startswith("gev "))
    assert commands
    for example in commands:
        args = shlex.split(example.replace("PROVIDER", "gemini"))[1:]
        if args[-1] == "--help" or args == ["--version"]:
            with pytest.raises(SystemExit, match="0"):
                main(args)
        elif args[0] in {"providers", "skill"}:
            _build_parser().parse_args(args)
        else:
            provider, *operations = args
            _provider_parser(provider).parse_args(operations)


@pytest.mark.req("SP-GEVANNI-156")
def test_bundled_example_job_reaches_the_validation_endpoint(tmp_path, monkeypatch):
    """The installed example can be sent for validation using the documented command."""
    package_example = BUNDLE.joinpath("examples", "image.json")
    example = json.loads(package_example.read_bytes())
    local = tmp_path / "image.json"
    local.write_bytes(package_example.read_bytes())

    def respond(request):
        if request.method == "GET":
            assert request.url.path == "/api/providers/gemini/schema"
            assert request.url.params["model"] == example["app_id"]
            return httpx.Response(
                200, json={"type": "object", "properties": {"prompt": {"type": "string"}}}
            )
        assert request.method == "POST"
        assert request.url.path == "/api/providers/gemini/jobs/validate"
        assert json.loads(request.content) == example
        return httpx.Response(200, json={"status": "valid", "app_id": example["app_id"]})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(**(kw | {"transport": httpx.MockTransport(respond)})),
    )
    assert main(["gemini", "validate", "-c", str(local), "--server", "https://test.example"]) == 0
