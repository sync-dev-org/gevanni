"""Rebuild the Playground in a temporary directory and check the packaged files."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def files(directory: Path) -> dict[str, bytes]:
    return {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file()
    }


def check(root: Path) -> int:
    packaged = files(root / "src" / "gevanni" / "server" / "webui")
    with TemporaryDirectory(prefix="gevanni-webui-") as output:
        subprocess.run(
            ["npm", "run", "build", "--", "--outDir", output, "--emptyOutDir"],
            cwd=root / "webui",
            check=True,
        )
        rebuilt = files(Path(output))
    differences = []
    for path in sorted(packaged.keys() | rebuilt.keys()):
        if path not in packaged:
            differences.append(f"Missing from package: {path}")
        elif path not in rebuilt:
            differences.append(f"Obsolete in package: {path}")
        elif packaged[path] != rebuilt[path]:
            differences.append(f"Changed: {path}")
    if differences:
        print("\n".join(differences))
        print("Run npm run build in webui/ and commit the updated package files.")
        return 1
    print(f"Packaged WebUI matches the rebuild ({len(rebuilt)} files).")
    return 0


if __name__ == "__main__":
    raise SystemExit(check(Path(__file__).resolve().parents[1]))
