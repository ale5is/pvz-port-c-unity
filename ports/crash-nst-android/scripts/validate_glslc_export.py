#!/usr/bin/env python3
"""Validate a DroidPlay GLSLC capture ZIP exported through Android SAF."""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys, tempfile, zipfile
from pathlib import Path, PurePosixPath

TITLE_ID = "0100D1B006744000"
REQUIRED = {"5bd75993ec1facc2.glslc", "88e276f8d34c2fbc.glslc"}
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_BYTES = 40 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

class ExportError(ValueError):
    pass

def validate_archive(archive: Path) -> dict:
    if not archive.is_file():
        raise ExportError(f"ZIP not found: {archive}")
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ExportError("ZIP exceeds the 40 MiB safety limit")
    try:
        zf = zipfile.ZipFile(archive, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ExportError(f"invalid ZIP: {exc}") from exc
    with zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            raise ExportError("ZIP contains duplicate entry names")
        if set(names) != REQUIRED | {"manifest.json"}:
            raise ExportError("ZIP must contain manifest.json and exactly the two required GLSLC files")
        for info in infos:
            p = PurePosixPath(info.filename)
            if p.is_absolute() or len(p.parts) != 1 or ".." in p.parts or "\\" in info.filename:
                raise ExportError(f"unsafe archive path: {info.filename}")
            if info.flag_bits & 1:
                raise ExportError("encrypted ZIP entries are not supported")
            if info.file_size > MAX_FILE_BYTES:
                raise ExportError(f"entry too large: {info.filename}")
            if (info.external_attr >> 16) & 0xF000 == 0xA000:
                raise ExportError(f"symbolic link is not allowed: {info.filename}")
        bad = zf.testzip()
        if bad:
            raise ExportError(f"CRC check failed: {bad}")
        try:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ExportError(f"manifest.json is invalid: {exc}") from exc
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
            raise ExportError("unsupported manifest schema_version")
        if str(manifest.get("title_id", "")).upper() != TITLE_ID:
            raise ExportError("manifest title_id does not match Crash NST")
        entries = manifest.get("files")
        if not isinstance(entries, list):
            raise ExportError("manifest files must be an array")
        by_name = {}
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                raise ExportError("manifest file entry must be an object with a name")
            if entry["name"] in by_name:
                raise ExportError(f"duplicate manifest entry: {entry['name']}")
            by_name[entry["name"]] = entry
        if set(by_name) != REQUIRED:
            raise ExportError("manifest must describe exactly the two required GLSLC files")
        verified = {}
        for name in sorted(REQUIRED):
            data = zf.read(name)
            meta = by_name[name]
            digest = hashlib.sha256(data).hexdigest()
            if meta.get("size_bytes") != len(data):
                raise ExportError(f"size mismatch for {name}")
            if not isinstance(meta.get("sha256"), str) or not SHA256_RE.fullmatch(meta["sha256"]):
                raise ExportError(f"invalid SHA-256 in manifest for {name}")
            if meta["sha256"] != digest:
                raise ExportError(f"SHA-256 mismatch for {name}")
            if len(data) < 0x48 or data[:4] != bytes.fromhex("91688619"):
                raise ExportError(f"invalid GLSLC magic/header: {name}")
            declared_size = int.from_bytes(data[0x44:0x48], "little")
            if declared_size != len(data):
                raise ExportError(f"GLSLC embedded length mismatch for {name}: {declared_size} != {len(data)}")
            verified[name] = {"size_bytes": len(data), "sha256": digest}
        return {"title_id": TITLE_ID, "files": verified}

def extract_verified(archive: Path, destination: Path) -> dict:
    report = validate_archive(archive)
    if destination.is_symlink():
        raise ExportError(f"refusing to use a symbolic-link destination: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    if not destination.is_dir():
        raise ExportError(f"destination is not a directory: {destination}")

    # Preflight every destination before writing either capture. A conflict in
    # the second file must not leave the first file partially installed.
    with zipfile.ZipFile(archive, "r") as zf:
        payloads = {name: zf.read(name) for name in sorted(REQUIRED)}
    for name, data in payloads.items():
        target = destination / name
        if target.is_symlink():
            raise ExportError(f"refusing to replace a symbolic link: {target}")
        if target.exists():
            if not target.is_file():
                raise ExportError(f"capture destination is not a regular file: {target}")
            if target.read_bytes() != data:
                raise ExportError(f"refusing to overwrite a different existing capture: {target}")

    # Write each missing file to a unique same-directory temporary file, then
    # atomically replace the final path. Existing identical captures are kept.
    for name, data in payloads.items():
        target = destination / name
        if target.exists():
            continue
        fd, temp_name = tempfile.mkstemp(prefix=f".{name}.", suffix=".tmp", dir=destination)
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, target)
        finally:
            try:
                temp.unlink()
            except FileNotFoundError:
                pass
    return report

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--extract-to", type=Path, help="extract validated captures to a directory")
    group.add_argument("--install-into", type=Path, help="install validated captures into a local extracted game version folder/glslc_capture")
    args = parser.parse_args()
    try:
        destination = args.install_into / "glslc_capture" if args.install_into else args.extract_to
        report = extract_verified(args.archive, destination) if destination else validate_archive(args.archive)
    except (ExportError, OSError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"valid": True, **report}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
