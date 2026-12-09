"""Claude Code skill delivery through the CLI, without a service or user-home writes."""

import json
import re
import shlex
import subprocess
import zipfile
from pathlib import Path

import httpx
import pytest
from typer.main import get_command
from typer.testing import CliRunner

from gevanni.cli import create_app
from gevanni.core import default_registry

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "src/gevanni/skills/gevanni"


@pytest.fixture
def skill_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)

    def no_network(*args, **kwargs):
        pytest.fail("Skill installation must not contact services or providers")

    monkeypatch.setattr(httpx, "Client", no_network)
    monkeypatch.setattr(httpx, "AsyncClient", no_network)
    return home


def invoke(*arguments):
    return CliRunner().invoke(create_app(), ["skill", *arguments], terminal_width=240)


def files_under(directory):
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


@pytest.mark.req("SP-GEVANNI-156")
@pytest.mark.parametrize("custom", [False, True])
def test_skill_install_copies_bundle_and_marks_ownership(skill_home, tmp_path, monkeypatch, custom):
    """Installation writes all bundled files at the default or explicitly configured root."""
    config = tmp_path / "Claude 日本語 config" if custom else skill_home / ".claude"
    if custom:
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    result = invoke("install")
    assert result.exit_code == 0, result.output
    destination = config / "skills/gevanni"
    assert str(destination) in result.stdout
    installed = files_under(destination)
    assert installed.pop(".gevanni-skill")
    assert installed == files_under(BUNDLE)
    assert "SKILL.md" in installed
    assert any(name.startswith("references/") for name in installed)
    if custom:
        assert not (skill_home / ".claude").exists()


@pytest.mark.req("SP-GEVANNI-156")
def test_skill_install_replaces_owned_files_and_removes_obsolete_files(skill_home):
    """Reinstalling refreshes edited files and removes resources from an older version."""
    destination = skill_home / ".claude/skills/gevanni"
    destination.mkdir(parents=True)
    (destination / ".gevanni-skill").write_text("previous version")
    (destination / "SKILL.md").write_text("old skill")
    (destination / "obsolete.txt").write_text("old resource")
    sibling = destination.parent / "another-skill"
    sibling.mkdir()
    (sibling / "SKILL.md").write_text("user skill")
    result = invoke("install")
    assert result.exit_code == 0, result.output
    assert (destination / "SKILL.md").read_bytes() == (BUNDLE / "SKILL.md").read_bytes()
    assert not (destination / "obsolete.txt").exists()
    assert (sibling / "SKILL.md").read_text() == "user skill"


@pytest.mark.req("SP-GEVANNI-156")
@pytest.mark.parametrize("operation", ["install", "uninstall"])
@pytest.mark.parametrize("existing", ["directory", "file", "marker-directory"])
def test_skill_commands_preserve_unowned_paths(skill_home, operation, existing):
    """An existing user skill or file is preserved and the failure explains how to proceed."""
    destination = skill_home / ".claude/skills/gevanni"
    destination.parent.mkdir(parents=True)
    if existing == "file":
        destination.write_text("user file")
        before = destination.read_bytes()
    else:
        destination.mkdir()
        (destination / "SKILL.md").write_text("user skill")
        if existing == "marker-directory":
            (destination / ".gevanni-skill").mkdir()
        before = files_under(destination)
    result = invoke(operation)
    assert result.exit_code == 1, result.output
    assert str(destination) in result.output
    assert ".gevanni-skill" in result.output
    assert "CLAUDE_CONFIG_DIR" in result.output
    assert "move" in result.output.lower()
    after = destination.read_bytes() if existing == "file" else files_under(destination)
    assert after == before


@pytest.mark.req("SP-GEVANNI-156")
@pytest.mark.parametrize("custom", [False, True])
def test_skill_uninstall_removes_only_owned_directory_and_missing_is_success(
    skill_home, tmp_path, monkeypatch, custom
):
    """Uninstall removes a marked skill, keeps siblings, and succeeds when run again."""
    config = tmp_path / "custom" if custom else skill_home / ".claude"
    if custom:
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    destination = config / "skills/gevanni"
    destination.mkdir(parents=True)
    (destination / ".gevanni-skill").write_text("owned")
    (destination / "SKILL.md").write_text("skill")
    sibling = destination.parent / "keep.txt"
    sibling.write_text("keep")
    result = invoke("uninstall")
    assert result.exit_code == 0, result.output
    assert str(destination) in result.stdout
    assert not destination.exists()
    assert sibling.read_text() == "keep"
    again = invoke("uninstall")
    assert again.exit_code == 0, again.output
    assert "not installed" in again.stdout.lower()


@pytest.mark.req("SP-GEVANNI-156")
@pytest.mark.parametrize("operation", [None, "install", "uninstall"])
def test_skill_help_explains_location_examples_related_commands_and_recovery(skill_home, operation):
    """Users can discover destinations, operations, and recovery before writing any files."""
    arguments = [operation, "--help"] if operation else ["--help"]
    result = invoke(*arguments)
    assert result.exit_code == 0, result.output
    output = " ".join(result.stdout.split())
    for element in (
        "Examples:",
        "Related:",
        "CLAUDE_CONFIG_DIR",
        "~/.claude/skills/gevanni",
        ".gevanni-skill",
        "Troubleshooting:",
        "gev skill install",
        "gev skill uninstall",
    ):
        assert element in output
    assert not (skill_home / ".claude").exists()


@pytest.mark.req("SP-GEVANNI-156")
def test_bundled_skill_has_frontmatter_and_resolvable_supporting_files():
    """Claude Code can discover the skill and follow its packaged references."""
    text = (BUNDLE / "SKILL.md").read_text(encoding="utf-8")
    _, frontmatter, body = text.split("---", 2)
    fields = dict(line.split(":", 1) for line in frontmatter.strip().splitlines())
    assert fields["name"].strip() == "gevanni"
    assert fields["description"].strip()
    assert "disable-model-invocation" not in fields
    links = re.findall(r"\]\(([^)]+)\)", body)
    assert links
    for link in links:
        assert (BUNDLE / link).is_file(), link


@pytest.mark.req("SP-GEVANNI-156")
def test_bundled_skill_commands_and_options_exist_in_the_cli():
    """Skill examples use only commands and options offered by the installed CLI."""
    providers = [provider.name for provider in default_registry().all()]
    commands = []
    for path in BUNDLE.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        commands.extend(re.findall(r"`(gev [^`\n]+)`", text))
        for block in re.findall(r"```(?:bash|sh|powershell)\n(.*?)```", text, re.S):
            commands.extend(line for line in block.splitlines() if line.startswith("gev "))
    assert commands
    for example in commands:
        for provider in providers if "PROVIDER" in example else [None]:
            args = shlex.split(example.replace("PROVIDER", provider or ""))[1:]
            command = get_command(create_app())
            context = command.context_class(command)
            while hasattr(command, "get_command") and args and not args[0].startswith("-"):
                assert args, example
                name = args.pop(0)
                command = command.get_command(context, name)
                assert command is not None, example
                context = command.context_class(command, parent=context)
            options = {option for param in command.get_params(context) for option in param.opts}
            for arg in args:
                if arg.startswith("-"):
                    assert arg.split("=", 1)[0] in options, example


@pytest.mark.req("SP-GEVANNI-156")
def test_bundled_example_job_validates_without_provider_access(cli_service):
    """The packaged JSON example passes service validation without generating media."""
    example = json.loads((BUNDLE / "examples/image.json").read_text(encoding="utf-8"))
    service = cli_service(transport=httpx.MockTransport(lambda r: pytest.fail("Provider called")))
    response = service.client.post("/api/providers/gemini/jobs/validate", json=example)
    assert response.status_code == 200, response.text


@pytest.mark.req("SP-GEVANNI-156")
def test_wheel_contains_all_skill_resources(tmp_path):
    """The distributable wheel carries the same skill and supporting files as the source."""
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    with zipfile.ZipFile(next(tmp_path.glob("*.whl"))) as wheel:
        resources = {
            name.removeprefix("gevanni/skills/gevanni/"): wheel.read(name)
            for name in wheel.namelist()
            if name.startswith("gevanni/skills/gevanni/")
        }
    assert resources and "SKILL.md" in resources
    assert resources == files_under(BUNDLE)
