"""Check built packages with the forbidden-word list before publishing them."""

import shutil
import subprocess
import sys
import tarfile
import unicodedata
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_package_words.py"

# Fictional words; tests never contain the real list, which stays out of public files.
WORDS = "\n  Quillfeather Labs  \n\n   \nhollowpine.invalid\ntern/ledger\n"
VARIANTS = ("quillfeather labs", "hollowpine.invalid", "tern/ledger")
CLEAN = b"import os\n\nURL = 'https://api.example.invalid/v1'\n"
# Line 3 differs in case and sits inside a longer token; line 5 uses full-width letters.
LEAKING = (
    b"import os\n\nURL = 'https://API.HOLLOWPINE.INVALID/v1'\nTIMEOUT = 5\n"
    + "OWNER = 'ＱＵＩＬＬＦＥＡＴＨＥＲ ＬＡＢＳ Inc.'\n".encode()
)


def word_list(directory: Path) -> Path:
    path = directory / "words.txt"
    path.write_text(WORDS, encoding="utf-8")
    return path


def wheel(path: Path, files: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def sdist(path: Path, files: dict[str, bytes], links: dict[str, str] | None = None) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, BytesIO(content))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            archive.addfile(info)
    return path


def package(directory: Path, kind: str, files: dict[str, bytes]) -> Path:
    if kind == "wheel":
        return wheel(directory / "gevanni-1.0.0-py3-none-any.whl", files)
    return sdist(directory / "gevanni-1.0.0.tar.gz", files)


def metadata(kind: str) -> dict[str, bytes]:
    if kind == "wheel":
        return {"gevanni-1.0.0.dist-info/METADATA": b"Metadata-Version: 2.4\nName: gevanni\n"}
    return {"gevanni-1.0.0/PKG-INFO": b"Metadata-Version: 2.4\nName: gevanni\n"}


def check(*args: str | Path, cwd: Path | None = None, script: Path = SCRIPT):
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        cwd=cwd,
        text=True,
        capture_output=True,
    )


def assert_word_hidden(output: str) -> None:
    shown = unicodedata.normalize("NFKC", output).casefold()
    assert not any(word in shown for word in VARIANTS)


@pytest.mark.req("SP-GEVANNI-149")
def test_packages_without_listed_words_pass(tmp_path):
    """Clean wheels, sdists, and installers pass; blank lines in the list match nothing."""
    wheel_file = package(tmp_path, "wheel", {"gevanni/client.py": CLEAN, **metadata("wheel")})
    sdist_file = package(tmp_path, "sdist", {"gevanni-1.0.0/src/client.py": CLEAN})
    installer = tmp_path / "gevanni-1.0.0-setup.exe"
    installer.write_bytes(b"MZ\x90\x00\xff\xfe" + CLEAN)
    result = check("--words", word_list(tmp_path), wheel_file, sdist_file, installer)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Forbidden word" not in result.stdout


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize(
    ("kind", "member"),
    [
        ("wheel", "gevanni/client.py"),
        ("wheel", "gevanni-1.0.0.dist-info/METADATA"),
        ("sdist", "gevanni-1.0.0/src/gevanni/client.py"),
        ("sdist", "gevanni-1.0.0/PKG-INFO"),
    ],
)
def test_listed_word_in_member_content_is_reported_by_line(tmp_path, kind, member):
    """Source files and package metadata report every line with a word, without the word."""
    files = {**metadata(kind), "gevanni/other.py": CLEAN, member: LEAKING}
    archive = package(tmp_path, kind, files)
    result = check("--words", word_list(tmp_path), archive)
    assert result.returncode != 0
    lines = result.stdout.splitlines()
    for line in (3, 5):
        assert f"Forbidden word in {archive} > {member} at line {line}." in lines
    assert len([line for line in lines if line.startswith("Forbidden word")]) == 2
    assert_word_hidden(result.stdout + result.stderr)


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize("kind", ["wheel", "sdist"])
@pytest.mark.parametrize(
    ("member", "shown"),
    [
        ("gevanni/QuillFeather Labs_adapter/client.py", "gevanni/***/client.py"),
        # A word that spans path components hides the whole name.
        ("gevanni/Tern/Ledger/client.py", "***"),
    ],
)
def test_listed_word_in_member_name_is_reported_without_the_word(tmp_path, kind, member, shown):
    """A file name containing a word is reported with the word's path components hidden."""
    archive = package(tmp_path, kind, {**metadata(kind), member: CLEAN})
    result = check("--words", word_list(tmp_path), archive)
    assert result.returncode != 0
    assert f"Forbidden word in the name {archive} > {shown}." in result.stdout
    assert_word_hidden(result.stdout + result.stderr)


@pytest.mark.req("SP-GEVANNI-149")
def test_listed_word_in_sdist_link_target_is_reported(tmp_path):
    """A symbolic link's target is the content published for that link."""
    archive = sdist(
        tmp_path / "gevanni-1.0.0.tar.gz",
        {"gevanni-1.0.0/PKG-INFO": CLEAN},
        links={"gevanni-1.0.0/docs": "../hollowpine.invalid/docs"},
    )
    result = check("--words", word_list(tmp_path), archive)
    assert result.returncode != 0
    assert f"Forbidden word in {archive} > gevanni-1.0.0/docs at line 1." in result.stdout
    assert_word_hidden(result.stdout + result.stderr)


@pytest.mark.req("SP-GEVANNI-149")
def test_installer_bytes_are_checked_by_line(tmp_path):
    """The installer is checked as bytes, even around non-text data."""
    installer = tmp_path / "gevanni-1.0.0-setup.exe"
    installer.write_bytes(b"MZ\x90\x00\xff\xfe\x00\n\x80\x81\nPublisher: HollowPine.Invalid\x00\n")
    result = check("--words", word_list(tmp_path), installer)
    assert result.returncode != 0
    assert f"Forbidden word in {installer} at line 3." in result.stdout
    assert_word_hidden(result.stdout + result.stderr)


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize(
    "text",
    ["zqx!!", "Publisher: ZQX toolkit", "Publisher: ｚｑｘ toolkit", " \tzqx"],
)
def test_listed_word_in_readable_installer_text_is_reported(tmp_path, text):
    """Readable installer text of five or more characters reveals even a short listed word."""
    words = tmp_path / "words.txt"
    words.write_text("zqx\n", encoding="utf-8")
    installer = tmp_path / "gevanni-1.0.0-setup.exe"
    installer.write_bytes(b"MZ\x00\n\xff\x80" + text.encode("utf-8") + b"\x00")
    result = check("--words", words, installer)
    assert result.returncode != 0
    assert f"Forbidden word in {installer} at line 2." in result.stdout
    assert "zqx" not in unicodedata.normalize("NFKC", result.stdout + result.stderr).casefold()


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize("boundary", [b"\x00", b"\xff", b"\x80", b"\x1b", b"\x7f"])
def test_short_word_in_non_text_installer_data_does_not_fail_the_check(tmp_path, boundary):
    """Short byte coincidences in binary data do not block an otherwise clean installer."""
    words = tmp_path / "words.txt"
    words.write_text("zqx\n", encoding="utf-8")
    installer = tmp_path / "gevanni-1.0.0-setup.exe"
    installer.write_bytes(
        b"MZ\x00The installer is ready.\n"
        + boundary
        + b"zqx"
        + boundary
        + b"zqx!"
        + boundary
        + b"Done."
    )
    result = check("--words", words, installer)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Forbidden word" not in result.stdout
    assert "zqx" not in unicodedata.normalize("NFKC", result.stdout + result.stderr).casefold()


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize("kind", ["wheel", "sdist"])
def test_short_listed_word_in_package_content_is_reported(tmp_path, kind):
    """Archive members still reveal listed words shorter than the installer text threshold."""
    words = tmp_path / "words.txt"
    words.write_text("zqx\n", encoding="utf-8")
    archive = package(tmp_path, kind, {"NOTICE": b"zqx"})
    result = check("--words", words, archive)
    assert result.returncode != 0
    assert f"Forbidden word in {archive} > NOTICE at line 1." in result.stdout
    assert "zqx" not in unicodedata.normalize("NFKC", result.stdout + result.stderr).casefold()


@pytest.mark.req("SP-GEVANNI-149")
def test_short_listed_word_in_plain_text_is_reported(tmp_path):
    """Text files checked before installer compilation still reveal a short word alone on a line."""
    words = tmp_path / "words.txt"
    words.write_text("zqx\n", encoding="utf-8")
    source = tmp_path / "constraints.txt"
    source.write_bytes("備考\t\r\nzqx\r\n".encode())
    result = check("--words", words, source)
    assert result.returncode != 0
    assert f"Forbidden word in {source} at line 2." in result.stdout
    assert "zqx" not in unicodedata.normalize("NFKC", result.stdout + result.stderr).casefold()


@pytest.mark.req("SP-GEVANNI-149")
def test_default_word_list_is_noren_words_at_repository_root(tmp_path):
    """Without --words, the list is read from the repository root, not the working directory."""
    repository = tmp_path / "repository"
    (repository / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, repository / "scripts" / SCRIPT.name)
    (repository / "noren-words.txt").write_text(WORDS, encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    installer = elsewhere / "gevanni-1.0.0-setup.exe"
    installer.write_bytes(b"MZ\nquillfeather labs\n")
    result = check(installer, cwd=elsewhere, script=repository / "scripts" / SCRIPT.name)
    assert result.returncode != 0
    assert f"Forbidden word in {installer} at line 2." in result.stdout


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize("words", [None, "\n  \n"])
def test_unusable_word_list_fails_the_check(tmp_path, words):
    """A missing or empty word list cannot let packages pass."""
    path = tmp_path / "words.txt"
    if words is not None:
        path.write_text(words, encoding="utf-8")
    installer = tmp_path / "gevanni-1.0.0-setup.exe"
    installer.write_bytes(b"MZ\n")
    result = check("--words", path, installer)
    assert result.returncode != 0
    assert "Could not read the word list" in result.stderr


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize("name", ["gevanni-1.0.0-py3-none-any.whl", "gevanni-1.0.0.tar.gz"])
def test_unreadable_package_fails_the_check(tmp_path, name):
    """A damaged archive cannot be checked, so it cannot pass."""
    archive = tmp_path / name
    archive.write_bytes(b"not an archive")
    result = check("--words", word_list(tmp_path), archive)
    assert result.returncode != 0
    assert f"Could not check {archive}" in result.stderr
