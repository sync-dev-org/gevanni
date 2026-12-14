"""Claude Code skill delivery through the CLI, without a service or user-home writes."""

import re
import subprocess
import zipfile
from email.parser import BytesParser
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

PACKAGE = Path(__file__).resolve().parents[1]
BUNDLE = PACKAGE / "src/gevanni_cli/skills/gevanni"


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


@pytest.fixture
def invoke(capsys):
    def run(*arguments):
        from gevanni_cli.cli import main

        try:
            exit_code = main(["skill", *arguments])
        except SystemExit as error:
            exit_code = error.code
        captured = capsys.readouterr()
        return SimpleNamespace(
            exit_code=exit_code, stdout=captured.out, output=captured.out + captured.err
        )

    return run


def files_under(directory):
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


@pytest.mark.req("SP-GEVANNI-156")
@pytest.mark.parametrize("custom", [False, True])
def test_skill_install_copies_bundle_and_marks_ownership(
    skill_home, tmp_path, monkeypatch, custom, invoke
):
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
def test_skill_install_replaces_owned_files_and_removes_obsolete_files(skill_home, invoke):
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
def test_skill_commands_preserve_unowned_paths(skill_home, operation, existing, invoke):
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
    skill_home, tmp_path, monkeypatch, custom, invoke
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
def test_skill_help_explains_location_examples_related_commands_and_recovery(
    skill_home, operation, invoke
):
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
@pytest.mark.req("SP-GEVANNI-73")
def test_wheel_contains_all_skill_resources(tmp_path):
    """The CLI wheel ships its Skill and runs with only the HTTP client installed."""
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)],
        cwd=PACKAGE,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    artifact = next(tmp_path.glob("gevanni_cli-*.whl"))
    with zipfile.ZipFile(artifact) as wheel:
        resources = {
            name.removeprefix("gevanni_cli/skills/gevanni/"): wheel.read(name)
            for name in wheel.namelist()
            if name.startswith("gevanni_cli/skills/gevanni/")
        }
        metadata_path = next(
            name for name in wheel.namelist() if name.endswith(".dist-info/METADATA")
        )
        metadata = BytesParser().parsebytes(wheel.read(metadata_path))
    assert metadata.get_all("Requires-Dist") == ["httpx>=0.27"]
    assert resources and "SKILL.md" in resources
    assert resources == files_under(BUNDLE)

    result = subprocess.run(
        [
            "uv",
            "run",
            "--isolated",
            "--no-project",
            "--with",
            str(artifact),
            "python",
            "-c",
            "from importlib.util import find_spec\n"
            "import subprocess\n"
            "import gevanni_cli\n"
            "assert find_spec('gevanni') is None\n"
            "assert find_spec('typer') is None\n"
            "subprocess.run(['gev', '--help'], check=True)\n",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "usage: gev" in result.stdout
