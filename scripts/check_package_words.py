"""Check packages for forbidden words before publishing them.

Usage: python scripts/check_package_words.py [--words FILE] PACKAGE...

Wheels (.whl) and sdists (.tar.gz) are checked member by member: every name, and the
content of every file, including the package metadata. Plain UTF-8 text files are checked
in full as well. Binary files, such as the Windows installer, are checked for printable
UTF-8 strings of at least five characters, with tabs allowed. Invalid UTF-8 and control
characters end a string. Words match like noren's check: NFKC, then case folding,
anywhere in a string. The output names files and lines but never prints the words.
"""

import argparse
import re
import sys
import tarfile
import unicodedata
import zipfile
import zlib
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HIDDEN = "***"
READ_ERRORS = (
    OSError,
    EOFError,
    NotImplementedError,
    tarfile.TarError,
    zipfile.BadZipFile,
    zlib.error,
)


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def load_words(path: Path) -> list[str]:
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    words = [normalized(line.strip()) for line in text.splitlines() if line.strip()]
    if not words:
        raise ValueError(f"{path} contains no words")
    return words


def contains(text: str, words: list[str]) -> bool:
    text = normalized(text)
    return any(word in text for word in words)


def hidden(text: str, words: list[str]) -> str:
    """Hide each path component that contains a word, or all of text if a word spans them."""
    parts = re.split(r"([/\\])", text)
    shown = "".join(HIDDEN if contains(part, words) else part for part in parts)
    return HIDDEN if contains(shown, words) else shown


def members(path: Path) -> Iterator[tuple[str | None, bytes | None]]:
    """Yield (member name, content); a plain file is one member without a name."""
    if path.name.endswith(".whl"):
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                yield info.filename, None if info.is_dir() else archive.read(info)
    elif path.name.endswith(".tar.gz"):
        with tarfile.open(path, "r:gz") as archive:
            for member in archive:
                if member.isfile():
                    file = archive.extractfile(member)
                    yield member.name, None if file is None else file.read()
                elif member.issym() or member.islnk():
                    yield member.name, member.linkname.encode()
                else:
                    yield member.name, None
    else:
        yield None, path.read_bytes()


def is_text(content: bytes) -> bool:
    """Recognize UTF-8 text, including tabs and CR/LF line endings, without binary data."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return all(char.isprintable() or char in "\t\r\n" for char in text)


def readable_strings(line: str) -> Iterator[str]:
    """Keep printable runs; five characters exclude short coincidences in compressed data."""
    text = "".join(
        char if char != "\ufffd" and (char.isprintable() or char == "\t") else "\x00"
        for char in line
    )
    for match in re.finditer(r"[^\x00]{5,}", text):
        yield match.group()


def check(path: Path, words: list[str]) -> list[str]:
    findings = []
    shown = hidden(str(path), words)
    for name, content in members(path):
        location = shown if name is None else f"{shown} > {hidden(name, words)}"
        if name is not None and contains(name, words):
            findings.append(f"Forbidden word in the name {location}.")
        if content is not None:
            binary = name is None and not is_text(content)
            text = content.decode("utf-8", errors="replace")
            for number, line in enumerate(text.split("\n"), start=1):
                strings = readable_strings(line) if binary else (line,)
                if any(contains(string, words) for string in strings):
                    findings.append(f"Forbidden word in {location} at line {number}.")
    return findings


def report(paths: list[Path], word_list: Path) -> int:
    """Print where forbidden words occur; return 0 only when every path was checked clean."""
    try:
        words = load_words(word_list)
    except (OSError, ValueError) as exc:
        print(f"Could not read the word list: {exc}", file=sys.stderr)
        return 1
    findings = []
    for path in paths:
        try:
            findings.extend(check(path, words))
        except READ_ERRORS as exc:
            print(
                f"Could not check {hidden(str(path), words)}: {hidden(str(exc), words)}",
                file=sys.stderr,
            )
            return 1
    if findings:
        print("\n".join(findings))
        return 1
    print(f"No forbidden words in {len(paths)} files.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("packages", nargs="+", type=Path, metavar="PACKAGE")
    parser.add_argument(
        "--words",
        type=Path,
        default=ROOT / "noren-words.txt",
        help="forbidden-word list, one word per line (default: noren-words.txt at the root)",
    )
    args = parser.parse_args()
    return report(args.packages, args.words)


if __name__ == "__main__":
    raise SystemExit(main())
