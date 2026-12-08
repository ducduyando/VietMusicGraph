"""Read an immutable archive directly from a known Git object and recover it locally."""

import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from .io import atomic_json, sha256

RESERVED = re.compile(r"^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)", re.I)


def _safe_name(name: str) -> PurePosixPath:
    parts = name.split("/")
    if not parts or any(
        not part
        or part in {".", ".."}
        or part.endswith((" ", "."))
        or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
        or RESERVED.match(part)
        for part in parts
    ):
        raise ValueError(f"Unsafe archive path: {name!r}")
    return PurePosixPath(name)


def recover_archive(root: Path, destination: Path, config: dict) -> dict:
    destination.mkdir(parents=True, exist_ok=True)
    remote_commit, source = config["commit"], config["path"]
    archive = destination / PurePosixPath(source).name
    if not archive.exists():
        with tempfile.NamedTemporaryFile(dir=destination, delete=False) as stream:
            partial = Path(stream.name)
            try:
                subprocess.run(
                    ["git", "cat-file", "blob", f"{remote_commit}:{source}"],
                    cwd=root,
                    stdout=stream,
                    stderr=subprocess.DEVNULL,
                    check=True,
                )
                stream.close()
                if sha256(partial) != config["sha256"]:
                    raise ValueError("Recovered Git blob failed SHA-256 verification")
                partial.replace(archive)
            except subprocess.CalledProcessError:
                raise ValueError("Dataset Git object unavailable; fetch origin main first") from None
            finally:
                if not stream.closed:
                    stream.close()
                partial.unlink(missing_ok=True)
    digest = sha256(archive)
    if digest != config["sha256"] or archive.stat().st_size != config["compressed_bytes"]:
        raise ValueError("Recovery archive size or SHA-256 differs from the supplied manifest")
    extracted = destination / "extracted"
    manifest = destination / "extraction_manifest.json"
    if manifest.exists():
        from .io import read_json

        previous = read_json(manifest)
        if previous["sha256"] != digest or not extracted.is_dir():
            raise ValueError("Existing extraction does not identify this verified archive")
        return previous
    if extracted.exists() and any(extracted.iterdir()):
        raise FileExistsError("Unfinished recovery directory exists; choose a new recovery directory")
    names = {}
    file_bytes = {}
    with tarfile.open(archive, mode="r:gz") as container:
        for member in container:
            path = _safe_name(member.name.rstrip("/") if member.isdir() else member.name)
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"Archive contains a non-regular member: {member.name!r}")
            for parent in reversed(path.parents):
                if str(parent) != ".":
                    existing = names.setdefault(str(parent).casefold(), (str(parent), False))
                    if existing != (str(parent), False):
                        raise ValueError(f"Conflicting archive directory: {parent}")
            key = str(path).casefold()
            existing = names.setdefault(key, (str(path), member.isfile()))
            if existing != (str(path), member.isfile()) or (member.isfile() and str(path) in file_bytes):
                raise ValueError(f"Conflicting archive entry: {path}")
            if member.isfile():
                file_bytes[str(path)] = member.size
        if len(file_bytes) != config["files"] or sum(file_bytes.values()) != config["bytes"]:
            raise ValueError("Archive file counts or uncompressed bytes differ from the supplied inventory")
    extracted.mkdir(exist_ok=True)
    with tarfile.open(archive, mode="r|gz") as container:
        for member in container:
            if not member.isfile():
                continue
            target = extracted.joinpath(*_safe_name(member.name).parts)
            if not target.resolve().is_relative_to(extracted.resolve()):
                raise ValueError("Archive output escapes isolated recovery directory")
            target.parent.mkdir(parents=True, exist_ok=True)
            stream = container.extractfile(member)
            if stream is None:
                raise ValueError(f"Unreadable archive member: {member.name}")
            with stream, target.open("xb") as output:
                shutil.copyfileobj(stream, output)
    result = {
        "commit": remote_commit,
        "path": source,
        "sha256": digest,
        "file_count": len(file_bytes),
        "uncompressed_bytes": sum(file_bytes.values()),
        "compressed_bytes": archive.stat().st_size,
        "path_preflight": "passed_regular_files_only",
    }
    atomic_json(manifest, result)
    return result
