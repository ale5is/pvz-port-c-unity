#!/usr/bin/env python3
"""Download and SHA-1 verify every artifact in the pinned Minecraft manifest.

Horizon 0.7.8's prepare step inspects client libraries that are not selected by
the runner's platform filter. Downloading the complete artifact list before
prepare avoids a misleading late failure on a missing LWJGL jar.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import time
import urllib.error
import urllib.request


RETRIES = 5
REQUIRED_ARTIFACT = "org/lwjgl/lwjgl-freetype/3.4.3/lwjgl-freetype-3.4.3.jar"


def sha1(path: Path) -> str:
    digest = hashlib.sha1()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(item: tuple[str, Path, str]) -> None:
    url, destination, checksum = item
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and sha1(destination) == checksum:
        return

    last_error = None
    for attempt in range(RETRIES):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
                temporary = Path(stream.name)
                request = urllib.request.Request(
                    url,
                    headers={"User-Agent": "PavoHorizon-CI/1.0"},
                )
                with urllib.request.urlopen(request, timeout=120) as response:
                    while chunk := response.read(1024 * 1024):
                        stream.write(chunk)

            actual = sha1(temporary)
            if actual != checksum:
                raise ValueError(
                    f"SHA-1 mismatch for {destination}: expected {checksum}, got {actual}"
                )
            temporary.replace(destination)
            return
        except (OSError, TimeoutError, urllib.error.URLError, ValueError) as error:
            last_error = error
            if attempt + 1 == RETRIES:
                break
            delay = min(2 ** attempt, 16)
            print(
                f"Retrying {destination} after attempt {attempt + 1}/{RETRIES}: "
                f"{error} (wait {delay}s)",
                flush=True,
            )
            time.sleep(delay)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    raise RuntimeError(
        f"Could not download verified Minecraft library {destination} "
        f"after {RETRIES} attempts: {last_error}"
    ) from last_error


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("libraries_dir", type=Path)
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    downloads_by_path: dict[str, tuple[str, Path, str]] = {}
    for library in manifest.get("libraries", []):
        artifact = library.get("downloads", {}).get("artifact")
        if not artifact:
            continue
        relative = Path(artifact["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Unsafe library path in Mojang manifest: {artifact['path']}")
        checksum = artifact.get("sha1", "").lower()
        if not re.fullmatch(r"[0-9a-f]{40}", checksum):
            raise ValueError(f"Missing or invalid SHA-1 for Minecraft library: {artifact['path']}")
        url = artifact.get("url")
        if not url:
            raise ValueError(f"Missing download URL for Minecraft library: {artifact['path']}")
        key = relative.as_posix()
        item = (url, args.libraries_dir / relative, checksum)
        previous = downloads_by_path.get(key)
        if previous is not None and previous[2] != checksum:
            raise ValueError(f"Conflicting Minecraft library checksums for {key}")
        downloads_by_path[key] = item

    required = downloads_by_path.get(REQUIRED_ARTIFACT)
    if required is None:
        raise SystemExit(
            f"Pinned Minecraft manifest does not contain required Horizon prepare dependency: "
            f"{REQUIRED_ARTIFACT}"
        )

    downloads = list(downloads_by_path.values())
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(download, downloads))

    missing = [str(item[1]) for item in downloads if not item[1].is_file() or sha1(item[1]) != item[2]]
    if missing:
        raise SystemExit("Minecraft libraries missing or failed SHA-1 verification: " + ", ".join(missing))
    print(
        f"Verified {len(downloads)} unique Minecraft library artifacts, including "
        f"{REQUIRED_ARTIFACT}, for Horizon prepare."
    )


if __name__ == "__main__":
    main()
